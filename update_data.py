import os
import json
import re
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

# =========================================================================
# 프로그램 명칭: KRA전국 승부예상AI_V12.00 (출마표 직속 크롤링 & 실시간 거리 엔진)
# =========================================================================
VERSION = "KRA전국 승부예상AI_V12.00"
API_KEY = os.environ.get("KRA_API_KEY", "")
URL = "http://apis.data.go.kr/B551015/racedetailresult/getracedetailresult"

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

# 🎯 [핵심] 각 경주별 페이지에서 진짜 거리(m)와 출전마를 1:1로 정확하게 낚아채는 직속 수집기
def scrape_chulmapyo_race_direct(meet_code, date_str, rc_no):
    url = f"https://race.kra.co.kr/chulmainfo/chulmaDetailInfoChulmapyo.do?Act=02&Sub=1&meet={meet_code}&rcDate={date_str}&rcNo={rc_no}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://race.kra.co.kr/"
    }
    horses = []
    race_distance = None

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=4) as res:
            raw = res.read()
            try: html = raw.decode('utf-8')
            except: html = raw.decode('euc-kr', errors='ignore')

        # 1. 🎯 페이지 상단 제목에서 진짜 거리(m) 단독 추출 (오차 0%)
        dist_match = re.search(r'제\s*' + str(int(rc_no)) + r'\s*경주[^\n\r<]*?(\d{3,4})\s*M', html, re.IGNORECASE)
        if not dist_match:
            dist_match = re.search(r'(\d{3,4})\s*M', html[:4000], re.IGNORECASE)
        if dist_match:
            clean_d = dist_match.group(1)
            if 800 <= int(clean_d) <= 3000:
                race_distance = clean_d

        # 2. 출전마 명단 추출
        tr_blocks = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.DOTALL | re.IGNORECASE)
        for tr in tr_blocks:
            tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.DOTALL | re.IGNORECASE)
            if len(tds) >= 8:
                clean_tds = [re.sub(r'<[^>]+>', '', td).strip() for td in tds]
                if clean_tds[0].isdigit() and 1 <= int(clean_tds[0]) <= 20:
                    gate = clean_tds[0]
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

                    horses.append({
                        "gate": gate, "name": name, "jockey": jockey, "trainer": trainer,
                        "weight": weight, "track": "양호", "rc_time": "", "past_time": "",
                        "g1f_time": "", "win_odds": "0", "pre_ord": "", "rc_cnt": "0",
                        "ord1_cnt": "0", "ord2_cnt": "0", "is_front": False, "actual_ord": "-"
                    })
    except:
        pass

    return horses, race_distance

def fetch_meet_data(meet_code, meet_name, date_str):
    now_kst_str = datetime.now(KST).strftime("%Y%m%d")

    # 1. 과거 경기 결과 (공공데이터 성적표 API 우선 조회)
    params = {
        "serviceKey": API_KEY,
        "pageNo": "1",
        "numOfRows": "180",
        "meet": meet_code,
        "rc_date": date_str
    }
    full_url = f"{URL}?{urllib.parse.urlencode(params)}"
    headers = {"User-Agent": "Mozilla/5.0"}

    races = {}

    try:
        req = urllib.request.Request(full_url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as response:
            xml_data = response.read()

        root = ET.fromstring(xml_data)
        items = root.findall(".//item")
        
        if items:
            for it in items:
                def gv(tag_list):
                    for t in tag_list:
                        n = it.find(t)
                        if n is not None and n.text and n.text.strip(): return n.text.strip()
                        for child in it:
                            tag_name = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                            if tag_name.lower() == t.lower() and child.text and child.text.strip():
                                return child.text.strip()
                    return ""

                raw_rc_no = gv(["rcNo", "rc_no"]) or "1"
                rc_no = str(int(raw_rc_no)) if raw_rc_no.isdigit() else raw_rc_no
                raw_gate = gv(["chulNo", "chul_no", "gateNo", "hrNo"]) or "0"
                gate = str(int(raw_gate)) if raw_gate.isdigit() else raw_gate
                name = clean_name(gv(["hrName", "hr_name"]) or "경주마")

                raw_jockey = gv(["jkName", "jk_name", "jockeyName", "jockey"]) or "기수"
                raw_trainer = gv(["trName", "tr_name", "trainerName", "trainer"]) or "조교사"
                jockey, trainer = sanitize_jockey_and_trainer(raw_jockey, raw_trainer)

                raw_dist = gv(["rcDist", "rc_dist", "distance", "dist", "rc_distance"]) or ""
                clean_dist = re.sub(r'[^0-9]', '', raw_dist)

                weight = gv(["wgBudam", "wg_budam", "weight"]) or "55.0"
                track = gv(["track", "track_state", "trackCond", "weather"]) or "양호"
                rc_time = gv(["rcTime", "rc_time", "record", "rcRecord", "ordTime"]) or ""
                past_time = gv(["bestRecord", "bestRcTime", "recentRecord", "recentRcTime", "preRcTime"]) or ""
                g1f_time = gv(["g1f", "g1f_time", "g1fTime", "g1fRecord", "g_1f"]) or ""
                win_odds = gv(["winOdds", "win_odds", "win_rate", "odds"]) or "0"
                pre_ord = gv(["preOrd", "pre_ord", "recentOrd", "preRcOrd"]) or ""
                rc_cnt = gv(["rcCnt", "rc_cnt", "totRcCnt"]) or "0"
                ord1_cnt = gv(["ord1Cnt", "ord1_cnt", "totOrd1Cnt"]) or "0"
                ord2_cnt = gv(["ord2Cnt", "ord2_cnt", "totOrd2Cnt"]) or "0"

                s1f_rank = gv(["g1p", "s1f", "g1pRank", "ord1p"]) or ""
                is_front = False
                if s1f_rank in ["1", "2", "01", "02"]: is_front = True
                elif str(pre_ord).strip() in ["1", "2", "01", "02"] and int(gate) <= 4: is_front = True

                ord_no = "-"
                direct_ord = gv(["ordNo", "ord_no", "ord", "rc_ord", "rcOrd", "rank", "rankNo", "chaksun"])
                if direct_ord and direct_ord.isdigit() and 0 < int(direct_ord) <= 20:
                    ord_no = str(int(direct_ord))
                else:
                    if date_str <= now_kst_str:
                        for child in it:
                            tag_low = (child.tag.split("}")[-1] if "}" in child.tag else child.tag).lower()
                            if any(ex in tag_low for ex in ["pre", "cnt", "s1f", "g1p", "g2p", "g3p", "g4p", "pass", "time", "rec"]):
                                continue
                            if any(k in tag_low for k in ["ord", "rank", "plc", "place", "chak"]):
                                txt = child.text.strip() if child.text else ""
                                if txt.isdigit() and 0 < int(txt) <= 20:
                                    ord_no = str(int(txt))
                                    break

                if date_str > now_kst_str:
                    ord_no = "-"

                key = f"{meet_name}_{rc_no}_{date_str}"
                if key not in races:
                    dist_val = clean_dist if clean_dist and int(clean_dist) >= 800 else "1200"
                    races[key] = {
                        "meet_code": meet_code, "meet_name": meet_name, "race_no": rc_no,
                        "race_date": date_str, "distance": dist_val, "track": track,
                        "version": VERSION, "horses": []
                    }

                if any(h["gate"] == gate or h["name"] == name for h in races[key]["horses"]):
                    continue

                races[key]["horses"].append({
                    "gate": gate, "name": name, "jockey": jockey, "trainer": trainer,
                    "weight": weight, "track": track, "rc_time": rc_time, "past_time": past_time,
                    "g1f_time": g1f_time, "win_odds": win_odds, "pre_ord": pre_ord,
                    "rc_cnt": rc_cnt, "ord1_cnt": ord1_cnt, "ord2_cnt": ord2_cnt,
                    "is_front": is_front, "actual_ord": ord_no
                })
    except:
        pass

    # 2. 🎯 [핵심 개선] 성적표 API가 빈 데이터인 새 경기 ➔ 출마표 상세 페이지 직속 크롤링!
    if not races:
        # 1경주부터 최대 16경주까지 순서대로 탐색 (출마표가 끝나는 즉시 루프 탈출)
        consecutive_empty = 0
        for r_num in range(1, 17):
            rc_str = str(r_num)
            scraped_horses, exact_dist = scrape_chulmapyo_race_direct(meet_code, date_str, rc_str)
            if scraped_horses:
                consecutive_empty = 0
                key = f"{meet_name}_{rc_str}_{date_str}"
                races[key] = {
                    "meet_code": meet_code, "meet_name": meet_name, "race_no": rc_str,
                    "race_date": date_str, "distance": exact_dist or "1200", "track": "양호",
                    "version": VERSION, "horses": scraped_horses
                }
            else:
                consecutive_empty += 1
                if r_num == 1: # 1경주부터 없으면 오늘 이 경마장은 경주 없음!
                    break
                if consecutive_empty >= 2: # 2연속 경주 없으면 당일 경주 끝!
                    break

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
    
    # 1. 지난 7일 중 경마일 (결과 업데이트)
    for i in range(7, 0, -1):
        d_obj = now - timedelta(days=i)
        if d_obj.weekday() in [4, 5, 6]:
            target_dates.append(d_obj.strftime("%Y%m%d"))
            
    # 2. 오늘 날짜 추가 (목요일 등)
    target_dates.append(now.strftime("%Y%m%d"))
    
    # 3. 이번 주말 경마일 (금/토/일 출마표)
    for i in range(1, 5):
        d_obj = now + timedelta(days=i)
        if d_obj.weekday() in [3, 4, 5, 6]: # 목, 금, 토, 일
            target_dates.append(d_obj.strftime("%Y%m%d"))

    unique_dates = sorted(list(set(target_dates)))
    print(f"⚡ 직속 실시간 수집 대상 경마일: {unique_dates}")

    for dt in unique_dates:
        for m_code, m_name in MEET_CONFIG:
            res = fetch_meet_data(m_code, m_name, dt)
            for r in res:
                k = f"{r.get('race_date')}_{r.get('meet_name')}_{r.get('race_no')}"
                if k in existing_races:
                    old_race = existing_races[k]
                    # 사용자가 입력해 둔 더비온 패드와 배당 보존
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
    
    # 정렬: 날짜순 ➔ 경마장순(제주➔부경➔서울) ➔ 경주번호순
    meet_order = {"제주": 1, "부산경남": 2, "영천": 2, "서울": 3}
    final_list.sort(key=lambda x: (
        x.get("race_date", ""),
        meet_order.get(x.get("meet_name"), 9),
        int(x.get("race_no", 99))
    ))

    return final_list

def main():
    if not API_KEY:
        print("❌ KRA_API_KEY 미설정")
        return

    all_races = sync_active_races()

    if all_races:
        with open("race_data.json", "w", encoding="utf-8") as f:
            json.dump(all_races, f, ensure_ascii=False, indent=2)
        print(f"🎉 성공: 직속 크롤링 및 거리 자동 동기화 완료! (총 {len(all_races)}개 경주)")

if __name__ == "__main__":
    main()
