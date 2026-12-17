import os
import json
import re
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

# =========================================================================
# 프로그램 명칭: KRA전국 승부예상AI_V12.00 (공식 출전표 API26_2 & 성적표 API 통합 엔진)
# =========================================================================
VERSION = "KRA전국 승부예상AI_V12.00"
API_KEY = os.environ.get("KRA_API_KEY", "")

RESULT_URL = "http://apis.data.go.kr/B551015/racedetailresult/getracedetailresult"
ENTRY_URL = "http://apis.data.go.kr/B551015/API26_2/entrySheet_2"

KST = timezone(timedelta(hours=9))

MEET_CONFIG = [
    ("1", "서울"),
    ("4", "영천"),
    ("2", "제주"),
    ("3", "부산경남")
]

JOCKEY_RATES = {
    "문세영": 33.2, "김용근": 24.5, "빅투아르": 25.1, "유승완": 21.0,
    "송재철": 19.5, "이혁": 19.2, "임다빈": 18.5, "장추열": 18.0,
    "임기원": 17.5, "이동하": 16.0, "조인권": 21.4, "마이아": 22.0,
    "서승운": 31.5, "최시대": 26.8, "다나카": 25.4, "다비드": 24.2,
    "유현명": 23.8, "정도윤": 22.5, "김혜선": 20.8, "김동영": 17.8,
    "이성재": 16.5, "송경윤": 15.2, "전진구": 14.8, "김어수": 14.5, "손경민": 14.0,
    "전현준": 26.5, "한영민": 24.2, "임재광": 21.8, "양민재": 19.5,
    "원유일": 18.2, "박재희": 17.5, "곽용남": 16.8, "김한남": 16.0,
    "강수한": 15.5, "이동준": 15.0, "안득수": 20.5, "정명일": 19.0
}

TRAINER_RATES = {
    "서홍수": 24.5, "송문길": 21.5, "배휴준": 20.8, "정호익": 19.5,
    "최용건": 19.0, "박재우": 17.2, "이강서": 16.8, "전승규": 16.0, "서인석": 15.0,
    "김영관": 28.0, "라이스": 25.2, "민장기": 22.1, "구영준": 18.5,
    "김도현": 18.2, "안우성": 18.0, "임성실": 17.5, "백광열": 18.8, "강은석": 15.5,
    "심도연": 23.5, "김태준": 21.0, "강대은": 20.5, "김길홍": 18.5,
    "윤덕상": 17.8, "김대연": 17.2, "이준호": 16.5, "문성호": 15.8, "고성동": 22.0
}

def clean_name(val):
    if not val: return ""
    v = re.sub(r'[\(\[\{].*?[\)\]\}]', '', str(val))
    return re.sub(r'[^가-힣a-zA-Z]', '', v).strip()

def sanitize_jockey_and_trainer(jockey, trainer):
    jk = clean_name(jockey)
    tr = clean_name(trainer)
    if tr == "문세영":
        if jk in TRAINER_RATES: jk, tr = tr, jk
        else: tr, jk = "관리팀", "문세영"
    if tr in ["서승운", "김용근", "빅투아르", "유승완", "최시대", "다나카"] and jk in TRAINER_RATES:
        jk, tr = tr, jk
    return jk, tr

def get_norm_meet(name):
    if name in ["부산경남", "영천", "부경"]: return "부산경남"
    return name

def gv(it, tag_list):
    for t in tag_list:
        n = it.find(t)
        if n is not None and n.text and n.text.strip():
            return n.text.strip()
        for child in it:
            tag_name = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            if tag_name.lower() == t.lower() and child.text and child.text.strip():
                return child.text.strip()
    return ""

# 행(<tr>) 단위로 안전하게 경주 순서와 거리를 파싱 (남의 경주 거리 섞임 방지)
def scrape_kra_timetable_and_distances(date_str):
    url = f"https://todayrace.kra.co.kr/race/raceTimeTable.do?searchDate={date_str}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    timeline_order = []
    dist_map = {}

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=4) as res:
            html = res.read().decode('utf-8', errors='ignore')

        trs = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.DOTALL | re.IGNORECASE)
        for tr in trs:
            text = re.sub(r'<[^>]+>', ' ', tr)
            m = re.search(r'(제주|서울|부경|부산경남|영천)\s*(\d+)\s*경주.*?(\d{3,4})\s*[Mm]', text)
            if m:
                m_name, r_no, dist = m.groups()
                norm_meet = "부산경남" if m_name in ["부경", "영천"] else m_name
                r_num = str(int(r_no))
                dist_map[(str(date_str), norm_meet, r_num)] = dist
                if m_name == "영천":
                    dist_map[(str(date_str), "영천", r_num)] = dist
                item_tuple = (str(date_str), norm_meet, r_num)
                if item_tuple not in timeline_order:
                    timeline_order.append(item_tuple)
    except:
        pass

    return timeline_order, dist_map

# 3차 백업용: 마사회 웹 출마표 상세 페이지 직접 크롤링 (말 명단 + 경주 거리)
def scrape_chulmapyo_race(meet_code, date_str, rc_no):
    url = f"https://race.kra.co.kr/chulmainfo/chulmaDetailInfoChulmapyo.do?Act=02&Sub=1&meet={meet_code}&rcDate={date_str}&rcNo={rc_no}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "https://race.kra.co.kr/"
    }
    horses = []
    scraped_dist = ""
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=4) as res:
            raw = res.read()
            try: html = raw.decode('utf-8')
            except: html = raw.decode('euc-kr', errors='ignore')

        # 해당 경주 단독 페이지 상단에서 정확한 거리 추출
        dm = re.search(r'(?:제\s*\d+\s*경주|거리)[^<]{0,40}?(\d{3,4})\s*[Mm]', html)
        if not dm:
            dm = re.search(r'(\d{3,4})\s*[Mm]', html)
        if dm and int(dm.group(1)) >= 800:
            scraped_dist = dm.group(1)

        tr_blocks = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.DOTALL | re.IGNORECASE)
        for tr in tr_blocks:
            tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.DOTALL | re.IGNORECASE)
            if len(tds) >= 8:
                clean_tds = [re.sub(r'<[^>]+>', '', td).strip() for td in tds]
                if clean_tds[0].isdigit() and 1 <= int(clean_tds[0]) <= 20:
                    gate = str(int(clean_tds[0]))
                    name = clean_name(clean_tds[1])
                    weight = "55.0"
                    jockey = "기수"
                    trainer = "조교사"
                    if len(clean_tds) >= 10:
                        weight = re.sub(r'[^0-9.]', '', clean_tds[6]) or "55.0"
                        jockey = clean_name(clean_tds[8])
                        trainer = clean_name(clean_tds[9])
                    elif len(clean_tds) >= 8:
                        weight = re.sub(r'[^0-9.]', '', clean_tds[5]) or "55.0"
                        jockey = clean_name(clean_tds[6])
                        trainer = clean_name(clean_tds[7])

                    jockey, trainer = sanitize_jockey_and_trainer(jockey, trainer)
                    if not any(h["gate"] == gate for h in horses):
                        horses.append({
                            "gate": gate, "name": name, "jockey": jockey, "trainer": trainer,
                            "weight": weight, "track": "양호", "rc_time": "", "past_time": "",
                            "g1f_time": "", "win_odds": "0", "pre_ord": "", "rc_cnt": "0",
                            "ord1_cnt": "0", "ord2_cnt": "0", "is_front": False, "actual_ord": "-"
                        })
    except:
        pass
    return horses, scraped_dist

def call_kra_api(base_url, meet_code, date_str, num_rows="200"):
    decoded_key = urllib.parse.unquote(API_KEY.strip())
    params = {
        "serviceKey": decoded_key,
        "pageNo": "1",
        "numOfRows": num_rows,
        "meet": meet_code,
        "rc_date": date_str
    }
    full_url = f"{base_url}?{urllib.parse.urlencode(params)}"
    headers = {"User-Agent": "Mozilla/5.0"}

    req = urllib.request.Request(full_url, headers=headers)
    with urllib.request.urlopen(req, timeout=8) as response:
        xml_data = response.read()
    root = ET.fromstring(xml_data)
    items = root.findall(".//item")
    result_code = gv(root, ["resultCode"])
    result_msg = gv(root, ["resultMsg"])
    return items, result_code, result_msg

LIVE_TIMELINE_CACHE = {}
LIVE_DIST_CACHE = {}

def fetch_meet_data(meet_code, meet_name, date_str):
    global LIVE_TIMELINE_CACHE, LIVE_DIST_CACHE
    now_kst_str = datetime.now(KST).strftime("%Y%m%d")

    if date_str not in LIVE_DIST_CACHE:
        t_order, d_map = scrape_kra_timetable_and_distances(date_str)
        LIVE_TIMELINE_CACHE[date_str] = t_order
        LIVE_DIST_CACHE[date_str] = d_map

    live_dist_map = LIVE_DIST_CACHE.get(date_str, {})
    t_order = LIVE_TIMELINE_CACHE.get(date_str, [])
    races = {}

    # 1단계: 시행된 경주 성적표 API 조회 (과거/오늘 완료 경기)
    if date_str <= now_kst_str:
        try:
            items, r_code, r_msg = call_kra_api(RESULT_URL, meet_code, date_str, "200")
            if items:
                print(f"✅ [성적표 API] {date_str} {meet_name}: {len(items)}건 수신")
                for it in items:
                    item_date = re.sub(r'[^0-9]', '', gv(it, ["rcDate", "rc_date"]))
                    if len(item_date) == 8 and item_date != date_str:
                        continue

                    raw_rc_no = gv(it, ["rcNo", "rc_no"]) or "1"
                    rc_no = str(int(raw_rc_no)) if raw_rc_no.isdigit() else raw_rc_no
                    raw_gate = gv(it, ["chulNo", "chul_no", "gateNo", "hrNo"]) or "0"
                    gate = str(int(raw_gate)) if raw_gate.isdigit() else raw_gate
                    name = clean_name(gv(it, ["hrName", "hr_name"]) or "경주마")

                    raw_jockey = gv(it, ["jkName", "jk_name", "jockeyName", "jockey"]) or "기수"
                    raw_trainer = gv(it, ["trName", "tr_name", "trainerName", "trainer"]) or "조교사"
                    jockey, trainer = sanitize_jockey_and_trainer(raw_jockey, raw_trainer)

                    raw_dist = gv(it, ["rcDist", "rc_dist", "distance", "dist", "rc_distance"]) or ""
                    clean_dist = re.sub(r'[^0-9]', '', raw_dist)

                    weight = gv(it, ["wgBudam", "wg_budam", "weight"]) or "55.0"
                    track = gv(it, ["track", "track_state", "trackCond", "weather"]) or "양호"
                    rc_time = gv(it, ["rcTime", "rc_time", "record", "rcRecord", "ordTime"]) or ""
                    past_time = gv(it, ["bestRecord", "bestRcTime", "recentRecord", "recentRcTime", "preRcTime"]) or ""
                    g1f_time = gv(it, ["g1f", "g1f_time", "g1fTime", "g1fRecord", "g_1f"]) or ""
                    win_odds = gv(it, ["winOdds", "win_odds", "win_rate", "odds"]) or "0"
                    pre_ord = gv(it, ["preOrd", "pre_ord", "recentOrd", "preRcOrd"]) or ""
                    rc_cnt = gv(it, ["rcCnt", "rc_cnt", "totRcCnt"]) or "0"
                    ord1_cnt = gv(it, ["ord1Cnt", "ord1_cnt", "totOrd1Cnt"]) or "0"
                    ord2_cnt = gv(it, ["ord2Cnt", "ord2_cnt", "totOrd2Cnt"]) or "0"

                    ord_no = "-"
                    direct_ord = gv(it, ["ordNo", "ord_no", "ord", "rc_ord", "rcOrd", "rank", "rankNo", "chaksun"])
                    if direct_ord and direct_ord.isdigit() and 0 < int(direct_ord) <= 20:
                        ord_no = str(int(direct_ord))
                    else:
                        for child in it:
                            tag_low = (child.tag.split("}")[-1] if "}" in child.tag else child.tag).lower()
                            if any(ex in tag_low for ex in ["pre", "cnt", "s1f", "g1p", "g2p", "g3p", "g4p", "pass", "time", "rec"]):
                                continue
                            if any(k in tag_low for k in ["ord", "rank", "plc", "place", "chak"]):
                                txt = child.text.strip() if child.text else ""
                                if txt.isdigit() and 0 < int(txt) <= 20:
                                    ord_no = str(int(txt))
                                    break

                    key = f"{meet_name}_{rc_no}_{date_str}"
                    if key not in races:
                        norm_m = get_norm_meet(meet_name)
                        # 공식 API 거리를 최우선으로 사용!
                        dist_lookup = clean_dist if (clean_dist and int(clean_dist) >= 800) else live_dist_map.get((str(date_str), norm_m, str(int(rc_no))), "1200")
                        races[key] = {
                            "meet_code": meet_code, "meet_name": meet_name, "race_no": rc_no,
                            "race_date": date_str, "distance": dist_lookup, "track": track,
                            "version": VERSION, "horses": []
                        }

                    if any(h["gate"] == gate or h["name"] == name for h in races[key]["horses"]):
                        continue

                    races[key]["horses"].append({
                        "gate": gate, "name": name, "jockey": jockey, "trainer": trainer,
                        "weight": weight, "track": track, "rc_time": rc_time, "past_time": past_time,
                        "g1f_time": g1f_time, "win_odds": win_odds, "pre_ord": pre_ord,
                        "rc_cnt": rc_cnt, "ord1_cnt": ord1_cnt, "ord2_cnt": ord2_cnt,
                        "is_front": False, "actual_ord": ord_no
                    })
        except Exception as e:
            print(f"⚠️ [성적표 API 예외] {date_str} {meet_name}: {e}")

    # 2단계: 공식 출전표 상세정보 API (API26_2/entrySheet_2) 조회 (새 경기 및 미확정 경기!)
    if not races:
        try:
            items, r_code, r_msg = call_kra_api(ENTRY_URL, meet_code, date_str, "300")
            if items:
                matched_cnt = 0
                for it in items:
                    item_date = re.sub(r'[^0-9]', '', gv(it, ["rcDate", "rc_date"]))
                    # 날짜가 명시되어 있으면 해당 날짜와 정확히 일치하는 경주만 수집
                    if len(item_date) == 8 and item_date != date_str:
                        continue

                    matched_cnt += 1
                    raw_rc_no = gv(it, ["rcNo", "rc_no"]) or "1"
                    rc_no = str(int(raw_rc_no)) if raw_rc_no.isdigit() else raw_rc_no
                    raw_gate = gv(it, ["chulNo", "chul_no", "gateNo", "hrNo"]) or "0"
                    gate = str(int(raw_gate)) if raw_gate.isdigit() else raw_gate
                    name = clean_name(gv(it, ["hrName", "hr_name"]) or "경주마")

                    raw_jockey = gv(it, ["jkName", "jk_name", "jockeyName", "jockey"]) or "기수"
                    raw_trainer = gv(it, ["trName", "tr_name", "trainerName", "trainer"]) or "조교사"
                    jockey, trainer = sanitize_jockey_and_trainer(raw_jockey, raw_trainer)

                    raw_dist = gv(it, ["rcDist", "rc_dist", "distance", "dist"]) or ""
                    clean_dist = re.sub(r'[^0-9]', '', raw_dist)

                    weight = gv(it, ["wgBudam", "wg_budam", "weight"]) or "55.0"
                    rc_cnt = gv(it, ["rcCntT", "rcCnt", "totRcCnt"]) or "0"
                    ord1_cnt = gv(it, ["ord1CntT", "ord1Cnt", "totOrd1Cnt"]) or "0"
                    ord2_cnt = gv(it, ["ord2CntT", "ord2Cnt", "totOrd2Cnt"]) or "0"

                    key = f"{meet_name}_{rc_no}_{date_str}"
                    if key not in races:
                        norm_m = get_norm_meet(meet_name)
                        # 공식 출전표 API의 rcDist를 최우선 신뢰!
                        dist_lookup = clean_dist if (clean_dist and int(clean_dist) >= 800) else live_dist_map.get((str(date_str), norm_m, str(int(rc_no))), "1200")
                        races[key] = {
                            "meet_code": meet_code, "meet_name": meet_name, "race_no": rc_no,
                            "race_date": date_str, "distance": dist_lookup, "track": "양호",
                            "version": VERSION, "horses": []
                        }

                    if any(h["gate"] == gate or h["name"] == name for h in races[key]["horses"]):
                        continue

                    races[key]["horses"].append({
                        "gate": gate, "name": name, "jockey": jockey, "trainer": trainer,
                        "weight": weight, "track": "양호", "rc_time": "", "past_time": "",
                        "g1f_time": "", "win_odds": "0", "pre_ord": "", "rc_cnt": rc_cnt,
                        "ord1_cnt": ord1_cnt, "ord2_cnt": ord2_cnt, "is_front": False, "actual_ord": "-"
                    })
                if matched_cnt > 0:
                    print(f"📋 [공식 출전표 API] {date_str} {meet_name}: {matched_cnt}건 수신")
            elif r_code and r_code != "00":
                print(f"⚠️ [출전표 API 응답] {date_str} {meet_name}: code={r_code}, msg={r_msg}")
        except Exception as e:
            print(f"⚠️ [출전표 API 예외] {date_str} {meet_name}: {e}")

    # 3단계: 1, 2단계 API 모두 빈 값일 때만 웹 출마표 직접 크롤링 백업
    if not races and t_order:
        norm_m = get_norm_meet(meet_name)
        for (r_dt, r_meet, r_no) in t_order:
            if r_dt == date_str and get_norm_meet(r_meet) == norm_m:
                scraped_horses, scraped_dist = scrape_chulmapyo_race(meet_code, date_str, r_no)
                if scraped_horses:
                    dist_lookup = scraped_dist or live_dist_map.get((str(date_str), norm_m, str(int(r_no))), "1200")
                    key = f"{meet_name}_{r_no}_{date_str}"
                    races[key] = {
                        "meet_code": meet_code, "meet_name": meet_name, "race_no": r_no,
                        "race_date": date_str, "distance": dist_lookup, "track": "양호",
                        "version": VERSION, "horses": scraped_horses
                    }

    # 출전마 번호순(1번, 2번, 3번...) 깔끔하게 정렬
    for r in races.values():
        r["horses"].sort(key=lambda h: int(h["gate"]) if str(h.get("gate", "")).isdigit() else 99)

    return list(races.values())

def sync_active_races():
    now = datetime.now(KST)
    existing_races = {}
    cutoff_date = (now - timedelta(days=70)).strftime("%Y%m%d")

    if os.path.exists("race_data.json"):
        try:
            with open("race_data.json", "r", encoding="utf-8") as f:
                old_list = json.load(f)
                for r in old_list:
                    r_date = str(r.get('race_date', ''))
                    if r_date >= cutoff_date:
                        k = f"{r_date}_{r.get('meet_name')}_{r.get('race_no')}"
                        existing_races[k] = r
        except:
            existing_races = {}

    target_dates = []
    # 1. 지난 7일 중 경마일(금/토/일) 추출 (실제 결과 업데이트)
    for i in range(7, 0, -1):
        d_obj = now - timedelta(days=i)
        if d_obj.weekday() in [4, 5, 6]:
            target_dates.append(d_obj.strftime("%Y%m%d"))

    # 2. 오늘 날짜
    target_dates.append(now.strftime("%Y%m%d"))

    # 3. 다가오는 6일 이내 금/토/일 출마표 추가 (이번 주 주말 경기 완벽 수집)
    for i in range(1, 7):
        d_obj = now + timedelta(days=i)
        if d_obj.weekday() in [4, 5, 6]:
            target_dates.append(d_obj.strftime("%Y%m%d"))

    unique_dates = sorted(list(set(target_dates)))
    print(f"⚡ 실시간 수집 대상 경마일: {unique_dates}")

    for dt in unique_dates:
        t_order, d_map = scrape_kra_timetable_and_distances(dt)
        LIVE_TIMELINE_CACHE[dt] = t_order
        LIVE_DIST_CACHE[dt] = d_map

        for m_code, m_name in MEET_CONFIG:
            res = fetch_meet_data(m_code, m_name, dt)
            for r in res:
                k = f"{r.get('race_date')}_{r.get('meet_name')}_{r.get('race_no')}"
                if k in existing_races:
                    old_race = existing_races[k]
                    if old_race.get("saved_derby"):
                        r["saved_derby"] = old_race["saved_derby"]
                    if old_race.get("manual_result"):
                        r["manual_result"] = old_race["manual_result"]
                    for new_h in r.get("horses", []):
                        old_h = next((h for h in old_race.get("horses", []) if str(h.get("gate")) == str(new_h.get("gate"))), None)
                        if old_h:
                            if old_h.get("saved_odds"):
                                new_h["saved_odds"] = old_h["saved_odds"]
                            if new_h.get("actual_ord") == "-" and old_h.get("actual_ord") not in ["-", "", None]:
                                new_h["actual_ord"] = old_h.get("actual_ord")
                existing_races[k] = r

    final_list = [r for k, r in existing_races.items() if str(r.get("race_date", "")) >= cutoff_date]

    def get_timeline_weight(race_item):
        dt = race_item["race_date"]
        m = get_norm_meet(race_item["meet_name"])
        r_no = str(int(race_item["race_no"]))

        if dt in LIVE_TIMELINE_CACHE:
            t_list = LIVE_TIMELINE_CACHE[dt]
            target_tuple = (dt, m, r_no)
            if target_tuple in t_list:
                return t_list.index(target_tuple)

        meet_fallback = {"제주": 1, "부산경남": 2, "영천": 2, "서울": 3}
        return 9999 + (meet_fallback.get(race_item["meet_name"], 9) * 100) + int(race_item["race_no"])

    final_list.sort(key=lambda x: (x["race_date"], get_timeline_weight(x)))
    return final_list

def main():
    if not API_KEY:
        print("❌ KRA_API_KEY 미설정")
        return

    all_races = sync_active_races()

    if all_races:
        with open("race_data.json", "w", encoding="utf-8") as f:
            json.dump(all_races, f, ensure_ascii=False, indent=2)
        print(f"🎉 성공: 공식 출전표 & 성적표 동기화 완료! (총 {len(all_races)}개 경주)")

if __name__ == "__main__":
    main()
