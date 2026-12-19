import json
import os
import re
import hashlib
from datetime import datetime, timezone, timedelta
from urllib.parse import quote, urljoin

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
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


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


def fetch_saramin(pages: int = 2) -> list[dict]:
    jobs = []
    keyword = quote("물리치료사")
    for page in range(1, pages + 1):
        url = (
            f"https://www.saramin.co.kr/zf_user/search/recruit"
            f"?searchType=search&searchword={keyword}&recruitPage={page}&recruitSort=reg_dt"
        )
        try:
            res = requests.get(url, headers=HEADERS, timeout=15)
            res.raise_for_status()
            soup = BeautifulSoup(res.text, "html.parser")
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
            print(f"[사람인 오류 p.{page}] {e}")
    return jobs


def fetch_medijob() -> list[dict]:
    jobs = []
    urls = [
        "https://www.medijob.cc/recruit/recruit_list.php?search_word=%EB%AC%BC%EB%A6%AC%EC%B9%98%EB%A3%8C%EC%82%AC",
        "https://www.medijob.cc/",
    ]
    for target_url in urls:
        try:
            res = requests.get(target_url, headers=HEADERS, timeout=15)
            res.raise_for_status()
            soup = BeautifulSoup(res.text, "html.parser")
            for a in soup.select("a[href*='recruit_view'], a[href*='view']"):
                title = clean_text(a.get_text())
                if len(title) < 6 or not re.search(r"물리|치료|재활|도수|병원|의원", title):
                    continue
                href = urljoin("https://www.medijob.cc/", a.get("href", ""))
                parent_text = clean_text(a.parent.get_text(" ")) if a.parent else title
                region_match = re.search(r"(서울|경기|인천|수원|부산|대구|대전|광주|울산|세종|강원|충북|충남|전북|전남|경북|경남|제주)[^\s,·|]{0,8}", parent_text)
                region = region_match.group(0) if region_match else "상세 확인"
                jobs.append({
                    "id": make_id("medijob", href, title),
                    "source": "메디잡",
                    "hospital": "메디잡 채용기관",
                    "title": title,
                    "region": region,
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
            print(f"[메디잡 오류] {e}")
    return jobs[:25]


def fetch_alba() -> list[dict]:
    jobs = []
    url = f"https://www.alba.co.kr/search/Search?wsSrchWord={quote('물리치료사')}"
    try:
        res = requests.get(url, headers=HEADERS, timeout=15)
        res.raise_for_status()
        soup = BeautifulSoup(res.text, "html.parser")
        for row in soup.select("tr, li.list-item, .goodsBox"):
            a = row.select_one("a[href*='/job/Detail']")
            if not a:
                continue
            title = clean_text(a.get_text())
            if len(title) < 4:
                continue
            href = urljoin("https://www.alba.co.kr", a.get("href", ""))
            row_text = clean_text(row.get_text(" "))
            comp_el = row.select_one(".company, .corp")
            hospital = clean_text(comp_el.get_text()) if comp_el else "기관명 확인"
            loc_el = row.select_one(".local, .area")
            region = clean_text(loc_el.get_text()) if loc_el else "지역 확인"
            pay_el = row.select_one(".pay, .salary")
            salary = clean_text(pay_el.get_text()) if pay_el else "협의"
            jobs.append({
                "id": make_id("alba", href, title),
                "source": "알바천국",
                "hospital": hospital,
                "title": title,
                "region": region,
                "field": detect_field(row_text),
                "salary": salary,
                "career": "신입·경력",
                "workType": "",
                "tags": extract_tags(row_text),
                "dday": "상시채용",
                "date": TODAY_STR,
                "url": href,
            })
    except Exception as e:
        print(f"[알바천국 오류] {e}")
    return jobs[:20]


def fetch_naver_cafe() -> list[dict]:
    client_id = os.getenv("NAVER_CLIENT_ID", "").strip()
    client_secret = os.getenv("NAVER_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return []

    jobs = []
    url = "https://openapi.naver.com/v1/search/cafearticle.json"
    headers = {
        "X-Naver-Client-Id": client_id,
        "X-Naver-Client-Secret": client_secret,
    }
    params = {"query": "물리치료사 채용 구인", "display": 25, "sort": "date"}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=15)
        res.raise_for_status()
        for item in res.json().get("items", []):
            title = clean_text(BeautifulSoup(item.get("title", ""), "html.parser").get_text())
            desc = clean_text(BeautifulSoup(item.get("description", ""), "html.parser").get_text())
            cafe = clean_text(item.get("cafename", "네이버 카페"))
            link = item.get("link", "#")
            blob = f"{title} {desc}"
            region_match = re.search(r"(서울|경기|인천|수원|부산|대구|대전|광주|울산|세종|강원|충북|충남|전북|전남|경북|경남|제주)[^\s,·|]{0,8}", blob)
            region = region_match.group(0) if region_match else "본문 확인"
            jobs.append({
                "id": make_id("naver", link, title),
                "source": "네이버카페",
                "hospital": cafe,
                "title": title,
                "region": region,
                "field": detect_field(blob),
                "salary": "본문 확인",
                "career": "본문 확인",
                "workType": "",
                "tags": extract_tags(blob),
                "dday": "카페글",
                "date": TODAY_STR,
                "url": link,
            })
    except Exception as e:
        print(f"[네이버 카페 API 오류] {e}")
    return jobs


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
    collected = []
    collected.extend(fetch_saramin(pages=2))
    collected.extend(fetch_medijob())
    collected.extend(fetch_alba())
    collected.extend(fetch_naver_cafe())

    existing = load_existing_jobs("jobs.json")

    seen = set()
    merged = []
    for job in collected + existing:
        key = (job.get("url") or "").strip() or f"{job.get('hospital')}|{job.get('title')}"
        if key in seen:
            continue
        seen.add(key)
        merged.append(job)

    merged = merged[:150]

    output = {
        "updated_at": UPDATED_AT,
        "count": len(merged),
        "jobs": merged,
    }
    with open("jobs.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"총 {len(merged)}건 저장 완료 ({UPDATED_AT})")


if __name__ == "__main__":
    main()
