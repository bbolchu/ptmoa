import json
import os
import re
import hashlib
from datetime import datetime, timezone, timedelta
from urllib.parse import quote, urljoin
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup

KST = timezone(timedelta(hours=9))
NOW = datetime.now(KST)
TODAY_STR = NOW.strftime("%Y-%m-%d")
UPDATED_AT = NOW.strftime("%Y-%m-%d %H:%M")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}

MOBILE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9",
}


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def decode_response(res: requests.Response) -> str:
    content = res.content
    for enc in ("utf-8", "cp949", "euc-kr"):
        try:
            text = content.decode(enc)
            if re.search(r"[가-힣]", text):
                return text
        except UnicodeDecodeError:
            continue
    res.encoding = res.apparent_encoding or "utf-8"
    return res.text


def make_id(source: str, url: str, title: str) -> str:
    raw = f"{source}|{url}|{title}".encode("utf-8")
    return f"{source}-{hashlib.md5(raw).hexdigest()[:10]}"


def detect_field(text: str) -> str:
    if re.search(r"신경계|재활병원|운동치료|보바스|PNF|NDT|중추신경", text, re.I):
        return "신경계"
    if re.search(r"도수|충격파|체외충격파", text, re.I):
        return "도수"
    if re.search(r"소아|아동|발달", text, re.I):
        return "소아"
    if re.search(r"스포츠|선수|필라테스", text, re.I):
        return "스포츠"
    if re.search(r"요양|주간보호|데이케어|복지관|노인", text, re.I):
        return "요양/센터"
    return "근골격계"


def extract_tags(text: str) -> list[str]:
    tags = []
    rules = [
        ("신입가능", r"신입|경력무관|무관"),
        ("주5일", r"주\s*5일|주5일"),
        ("교육비지원", r"교육비|학회비|보수교육|써티"),
        ("기숙사", r"기숙사|사택|원룸"),
        ("인센티브", r"인센티브|인센|성과급"),
    ]
    for label, pattern in rules:
        if re.search(pattern, text):
            tags.append(label)
    return tags


def extract_region(text: str) -> str:
    m = re.search(
        r"(서울|경기|인천|수원|성남|용인|고양|부천|안양|화성|평택|남양주|의정부|부산|대구|대전|광주|울산|세종|강원|충북|충남|전북|전남|경북|경남|제주)[^\s,·|/\)\]]{0,10}",
        text or "",
    )
    return m.group(0) if m else "상세 확인"


def fetch_saramin(pages: int = 2) -> tuple[list[dict], str]:
    jobs = []
    keyword = quote("물리치료사")
    last_status = "OK"
    for page in range(1, pages + 1):
        url = (
            f"https://www.saramin.co.kr/zf_user/search/recruit"
            f"?searchType=search&searchword={keyword}&recruitPage={page}&recruitSort=reg_dt"
        )
        try:
            res = requests.get(url, headers=HEADERS, timeout=15)
            last_status = f"HTTP {res.status_code}"
            res.raise_for_status()
            soup = BeautifulSoup(decode_response(res), "html.parser")
            items = soup.select(".item_recruit")
            for item in items:
                a_tag = item.select_one(".job_tit a")
                if not a_tag:
                    continue
                title = clean_text(a_tag.get_text())
                href = urljoin("https://www.saramin.co.kr", a_tag.get("href", ""))
                comp_el = item.select_one(".corp_name a")
                hospital = clean_text(comp_el.get_text()) if comp_el else "병원명 확인"

                conds = [clean_text(s.get_text()) for s in item.select(".job_condition span")]
                region = conds[0] if len(conds) > 0 else "지역 확인"
                career = conds[1] if len(conds) > 1 else "경력무관"
                work_type = conds[3] if len(conds) > 3 else ""

                date_el = item.select_one(".job_date .date")
                dday = clean_text(date_el.get_text()) if date_el else "상시채용"

                blob = f"{title} {hospital} {' '.join(conds)}"
                jobs.append({
                    "id": make_id("saramin", href, title),
                    "source": "사람인",
                    "hospital": hospital,
                    "title": title,
                    "region": region,
                    "field": detect_field(blob),
                    "salary": "면접 후 결정",
                    "career": career,
                    "workType": work_type,
                    "tags": extract_tags(blob),
                    "dday": dday,
                    "date": TODAY_STR,
                    "url": href,
                })
        except Exception as e:
            last_status = f"ERROR: {e}"
            print(f"[사람인 오류 p.{page}] {e}")
    return jobs, last_status


def fetch_jobkorea() -> tuple[list[dict], str]:
    jobs = []
    keyword = quote("물리치료사")
    urls = [
        (f"https://www.jobkorea.co.kr/Search/?stext={keyword}&tabType=recruit&Page_No=1", HEADERS),
        (f"https://m.jobkorea.co.kr/Search/?stext={keyword}&tabType=recruit", MOBILE_HEADERS),
    ]
    last_status = "미시도"
    for url, hdr in urls:
        try:
            res = requests.get(url, headers=hdr, timeout=15)
            last_status = f"HTTP {res.status_code}"
            if res.status_code != 200:
                continue
            soup = BeautifulSoup(decode_response(res), "html.parser")
            seen_href = set()

            # 다양한 잡코리아 마크업 패턴 대응
            cards = soup.select("article.list-item, li.list-post, .recruit-info .list-default li, [data-gno]")
            for card in cards:
                a_tag = card.select_one("a[href*='GI_Read'], a.title, a.name, a[href*='/Recruit/GI_Read']")
                if not a_tag:
                    continue
                href = urljoin("https://www.jobkorea.co.kr", a_tag.get("href", ""))
                if not href or href in seen_href:
                    continue
                title = clean_text(a_tag.get_text())
                if len(title) < 4:
                    continue
                seen_href.add(href)

                comp_el = card.select_one(".post-list-corp a, .corp-name a, .name, .company")
                hospital = clean_text(comp_el.get_text()) if comp_el else "병원명 확인"
                if hospital == title:
                    hospital = "잡코리아 채용기관"

                card_text = clean_text(card.get_text(" "))
                region = extract_region(card_text)
                dday_m = re.search(r"(~\s*\d{2}/\d{2}|D-\d+|상시채용|채용시)", card_text)
                dday = dday_m.group(1) if dday_m else "채용시"

                jobs.append({
                    "id": make_id("jobkorea", href, title),
                    "source": "잡코리아",
                    "hospital": hospital,
                    "title": title,
                    "region": region,
                    "field": detect_field(card_text),
                    "salary": "면접 후 결정",
                    "career": "신입·경력",
                    "workType": "",
                    "tags": extract_tags(card_text),
                    "dday": dday,
                    "date": TODAY_STR,
                    "url": href,
                })

            # Fallback: GI_Read 링크 직접 탐색
            if not jobs:
                for a_tag in soup.select("a[href*='GI_Read']"):
                    href = urljoin("https://www.jobkorea.co.kr", a_tag.get("href", ""))
                    title = clean_text(a_tag.get_text())
                    if len(title) < 6 or href in seen_href:
                        continue
                    seen_href.add(href)
                    parent_text = clean_text(a_tag.parent.parent.get_text(" ")) if a_tag.parent and a_tag.parent.parent else title
                    jobs.append({
                        "id": make_id("jobkorea", href, title),
                        "source": "잡코리아",
                        "hospital": "잡코리아 채용기관",
                        "title": title,
                        "region": extract_region(parent_text),
                        "field": detect_field(parent_text),
                        "salary": "면접 후 결정",
                        "career": "신입·경력",
                        "workType": "",
                        "tags": extract_tags(parent_text),
                        "dday": "채용시",
                        "date": TODAY_STR,
                        "url": href,
                    })

            if jobs:
                break
        except Exception as e:
            last_status = f"ERROR: {e}"
            print(f"[잡코리아 오류] {e}")
    return jobs[:30], last_status


def fetch_incruit() -> tuple[list[dict], str]:
    jobs = []
    keyword = quote("물리치료사")
    url = f"https://search.incruit.com/list/search.asp?col=job&kw={keyword}&startno=0"
    last_status = "미시도"
    try:
        res = requests.get(url, headers=HEADERS, timeout=15)
        last_status = f"HTTP {res.status_code}"
        res.raise_for_status()
        soup = BeautifulSoup(decode_response(res), "html.parser")
        seen = set()
        for li in soup.select("ul.c_row, .cBbslist_contenst li, .job_list li"):
            a_tag = li.select_one("a[href*='job.incruit.com/jobdb_info/jobpost'], .cell_mid a")
            if not a_tag:
                continue
            href = urljoin("https://job.incruit.com", a_tag.get("href", ""))
            title = clean_text(a_tag.get_text())
            if len(title) < 4 or href in seen:
                continue
            seen.add(href)
            comp_el = li.select_one(".cpname, .cell_first a")
            hospital = clean_text(comp_el.get_text()) if comp_el else "인크루트 채용기관"
            row_text = clean_text(li.get_text(" "))
            dday_m = re.search(r"(~\s*\d{2}\.\d{2}|D-\d+|상시채용|채용시)", row_text)
            dday = dday_m.group(1) if dday_m else "채용시"

            jobs.append({
                "id": make_id("incruit", href, title),
                "source": "인크루트",
                "hospital": hospital,
                "title": title,
                "region": extract_region(row_text),
                "field": detect_field(row_text),
                "salary": "면접 후 결정",
                "career": "신입·경력",
                "workType": "",
                "tags": extract_tags(row_text),
                "dday": dday,
                "date": TODAY_STR,
                "url": href,
            })

        if not jobs:
            for a_tag in soup.select("a[href*='jobpost.asp']"):
                href = urljoin("https://job.incruit.com", a_tag.get("href", ""))
                title = clean_text(a_tag.get_text())
                if len(title) < 5 or href in seen:
                    continue
                seen.add(href)
                parent_text = clean_text(a_tag.parent.parent.get_text(" ")) if a_tag.parent and a_tag.parent.parent else title
                jobs.append({
                    "id": make_id("incruit", href, title),
                    "source": "인크루트",
                    "hospital": "인크루트 채용기관",
                    "title": title,
                    "region": extract_region(parent_text),
                    "field": detect_field(parent_text),
                    "salary": "면접 후 결정",
                    "career": "신입·경력",
                    "workType": "",
                    "tags": extract_tags(parent_text),
                    "dday": "채용시",
                    "date": TODAY_STR,
                    "url": href,
                })
    except Exception as e:
        last_status = f"ERROR: {e}"
        print(f"[인크루트 오류] {e}")
    return jobs[:25], last_status


def fetch_medijob() -> tuple[list[dict], str]:
    jobs = []
    urls = [
        "https://www.medijob.cc/recruit/recruit_list.php?search_word=%EB%AC%BC%EB%A6%AC%EC%B9%98%EB%A3%8C%EC%82%AC",
        "https://www.medijob.cc/recruit/recruit_list.php?job_type=10",
        "https://www.medijob.cc/",
    ]
    last_status = "미시도"
    seen = set()
    for target_url in urls:
        try:
            res = requests.get(target_url, headers=HEADERS, timeout=15)
            last_status = f"HTTP {res.status_code}"
            if res.status_code != 200:
                continue
            soup = BeautifulSoup(decode_response(res), "html.parser")
            for a in soup.select("a[href*='recruit'], a[href*='view'], a[href*='detail']"):
                title = clean_text(a.get_text())
                if len(title) < 6 or not re.search(r"물리|치료|재활|도수|병원|의원|정형", title):
                    continue
                href = urljoin("https://www.medijob.cc/", a.get("href", ""))
                if href in seen:
                    continue
                seen.add(href)
                parent_text = clean_text(a.parent.parent.get_text(" ")) if a.parent and a.parent.parent else title
                jobs.append({
                    "id": make_id("medijob", href, title),
                    "source": "메디잡",
                    "hospital": "메디잡 채용기관",
                    "title": title,
                    "region": extract_region(parent_text),
                    "field": detect_field(parent_text),
                    "salary": "면접 후 결정",
                    "career": "경력무관",
                    "workType": "",
                    "tags": extract_tags(parent_text),
                    "dday": "채용시",
                    "date": TODAY_STR,
                    "url": href,
                })
            if jobs:
                break
        except Exception as e:
            last_status = f"ERROR: {e}"
            print(f"[메디잡 오류] {e}")
    return jobs[:25], last_status


def fetch_alba() -> tuple[list[dict], str]:
    jobs = []
    keyword = quote("물리치료사")
    urls = [
        (f"https://www.alba.co.kr/search/Search?wsSrchWord={keyword}", HEADERS),
        (f"https://m.alba.co.kr/search/Search?wsSrchWord={keyword}", MOBILE_HEADERS),
    ]
    last_status = "미시도"
    seen = set()
    for url, hdr in urls:
        try:
            res = requests.get(url, headers=hdr, timeout=15)
            last_status = f"HTTP {res.status_code}"
            if res.status_code != 200:
                continue
            soup = BeautifulSoup(decode_response(res), "html.parser")
            for a in soup.select("a[href*='/job/Detail'], a[href*='adid=']"):
                href = urljoin(url, a.get("href", ""))
                title = clean_text(a.get_text())
                if len(title) < 4 or href in seen:
                    continue
                seen.add(href)
                row = a.find_parent(["tr", "li", "article", "div"])
                row_text = clean_text(row.get_text(" ")) if row else title
                comp_el = row.select_one(".company, .corp, .store") if row else None
                hospital = clean_text(comp_el.get_text()) if comp_el else "기관명 확인"
                pay_el = row.select_one(".pay, .salary") if row else None
                salary = clean_text(pay_el.get_text()) if pay_el else "협의"
                jobs.append({
                    "id": make_id("alba", href, title),
                    "source": "알바천국",
                    "hospital": hospital,
                    "title": title,
                    "region": extract_region(row_text),
                    "field": detect_field(row_text),
                    "salary": salary,
                    "career": "신입·경력",
                    "workType": "",
                    "tags": extract_tags(row_text),
                    "dday": "상시채용",
                    "date": TODAY_STR,
                    "url": href,
                })
            if jobs:
                break
        except Exception as e:
            last_status = f"ERROR: {e}"
            print(f"[알바천국 오류] {e}")
    return jobs[:20], last_status


def fetch_work24_api() -> tuple[list[dict], str]:
    auth_key = os.getenv("WORK24_AUTH_KEY", "").strip()
    if not auth_key:
        return [], "API키 미설정"

    jobs = []
    url = "https://www.work24.go.kr/cm/openApi/call/wk/callOpenApiSvcInfo210L01.do"
    params = {
        "authKey": auth_key,
        "callTp": "L",
        "returnType": "XML",
        "startPage": "1",
        "display": "30",
        "keyword": "물리치료사",
    }
    try:
        res = requests.get(url, params=params, timeout=15)
        res.raise_for_status()
        root = ET.fromstring(res.content)
        for item in root.findall(".//wanted"):
            title = clean_text(item.findtext("title", ""))
            hospital = clean_text(item.findtext("company", "기관명 확인"))
            region = clean_text(item.findtext("region", "지역 확인"))
            sal_tp = clean_text(item.findtext("salTpNm", ""))
            sal = clean_text(item.findtext("sal", ""))
            salary = f"{sal_tp} {sal}".strip() or "면접 후 결정"
            career = clean_text(item.findtext("career", "경력무관"))
            close_dt = clean_text(item.findtext("closeDt", "채용시"))
            link = clean_text(item.findtext("wantedInfoUrl", "https://www.work24.go.kr/"))
            blob = f"{title} {hospital} {region} {salary} {career}"
            jobs.append({
                "id": make_id("work24", link, title),
                "source": "고용24",
                "hospital": hospital,
                "title": title,
                "region": region,
                "field": detect_field(blob),
                "salary": salary,
                "career": career,
                "workType": "",
                "tags": extract_tags(blob),
                "dday": close_dt,
                "date": TODAY_STR,
                "url": link,
            })
        return jobs, f"HTTP {res.status_code}"
    except Exception as e:
        print(f"[고용24 API 오류] {e}")
        return [], f"ERROR: {e}"


def fetch_naver_cafe() -> tuple[list[dict], str]:
    client_id = os.getenv("NAVER_CLIENT_ID", "").strip()
    client_secret = os.getenv("NAVER_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return [], "API키 미설정"

    jobs = []
    url = "https://openapi.naver.com/v1/search/cafearticle.json"
    headers = {
        "X-Naver-Client-Id": client_id,
        "X-Naver-Client-Secret": client_secret,
    }
    params = {"query": "물리치료사 채용 구인", "display": 30, "sort": "date"}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=15)
        res.raise_for_status()
        for item in res.json().get("items", []):
            title = clean_text(BeautifulSoup(item.get("title", ""), "html.parser").get_text())
            desc = clean_text(BeautifulSoup(item.get("description", ""), "html.parser").get_text())
            cafe = clean_text(item.get("cafename", "네이버 카페"))
            link = item.get("link", "#")
            blob = f"{title} {desc}"
            jobs.append({
                "id": make_id("naver", link, title),
                "source": "네이버카페",
                "hospital": cafe,
                "title": title,
                "region": extract_region(blob),
                "field": detect_field(blob),
                "salary": "본문 확인",
                "career": "본문 확인",
                "workType": "",
                "tags": extract_tags(blob),
                "dday": "카페글",
                "date": TODAY_STR,
                "url": link,
            })
        return jobs, f"HTTP {res.status_code}"
    except Exception as e:
        print(f"[네이버 카페 API 오류] {e}")
        return [], f"ERROR: {e}"


def load_existing_jobs(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("jobs", []) if isinstance(data, dict) else []
    except Exception:
        return []


def main():
    fetchers = [
        ("사람인", lambda: fetch_saramin(pages=2)),
        ("잡코리아", fetch_jobkorea),
        ("인크루트", fetch_incruit),
        ("메디잡", fetch_medijob),
        ("알바천국", fetch_alba),
        ("고용24", fetch_work24_api),
        ("네이버카페", fetch_naver_cafe),
    ]

    collected = []
    summary = {}
    for name, fn in fetchers:
        items, status = fn()
        summary[name] = {"count": len(items), "status": status}
        print(f"[{name}] {len(items)}건 수집 ({status})")
        collected.extend(items)

    existing = load_existing_jobs("jobs.json")

    seen = set()
    merged = []
    for job in collected + existing:
        key = (job.get("url") or "").strip() or f"{job.get('hospital')}|{job.get('title')}"
        if key in seen:
            continue
        seen.add(key)
        merged.append(job)

    merged = merged[:200]

    output = {
        "updated_at": UPDATED_AT,
        "count": len(merged),
        "summary": summary,
        "jobs": merged,
    }
    with open("jobs.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"=== 총 {len(merged)}건 저장 완료 ({UPDATED_AT}) ===")


if __name__ == "__main__":
    main()
