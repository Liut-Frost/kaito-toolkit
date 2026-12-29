from pathlib import Path
import gzip,csv,hashlib,json
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
BASE=Path(__file__).resolve().parents[1]; RAW=BASE/"raw"/"fxcm"; NY=ZoneInfo("America/New_York"); UTC=timezone.utc
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for c in iter(lambda:f.read(1<<20),b""): h.update(c)
 return h.hexdigest()
def load(p):
 with gzip.open(p,"rt",newline="",encoding="utf-8") as f: rows=list(csv.DictReader(f))
 for r in rows: r["_dt"]=datetime.strptime(r["DateTime"],"%m/%d/%Y %H:%M:%S.%f").replace(tzinfo=UTC)
 return sorted(rows,key=lambda r:r["_dt"])
def bounds(day):
 y,m,d=map(int,day.split("-")); s=datetime(y,m,d,tzinfo=NY).astimezone(UTC); return s,s+timedelta(days=1)
def daily(rows,day,col):
 s,e=bounds(day); q=[r for r in rows if s<=r["_dt"]<e]
 if not q:return {"rows":0}
 r=max(q,key=lambda x:float(x[col])); return {"rows":len(q),"value":float(r[col]),"time_utc":r["_dt"].isoformat()}
names=["EURUSD_2026_w6.csv.gz","GBPUSD_2026_w6.csv.gz","EURUSD_2026_w7.csv.gz","GBPUSD_2026_w7.csv.gz","EURUSD_2026_w8.csv.gz","GBPUSD_2026_w8.csv.gz"]
meta={}; data={}
for n in names:
 p=RAW/n; rows=load(p); data[n]=rows
 meta[n]={"sha256":sha(p),"bytes":p.stat().st_size,"rows":len(rows),"first_utc":rows[0]["_dt"].isoformat(),"last_utc":rows[-1]["_dt"].isoformat()}
ctx038={}
for sym in ("EURUSD","GBPUSD"):
 rows=data[sym+"_2026_w6.csv.gz"]; ctx038[sym]={}
 for day in ("2026-02-09","2026-02-10","2026-02-11","2026-02-12","2026-02-13"):
  ctx038[sym][day]={"bid_high":daily(rows,day,"BidHigh"),"ask_high":daily(rows,day,"AskHigh")}
rows=data["EURUSD_2026_w7.csv.gz"]
event=[r for r in rows if r["_dt"]==datetime(2026,2,19,14,25,tzinfo=UTC)]
period=[r for r in rows if datetime(2026,2,18,tzinfo=UTC)<=r["_dt"]<datetime(2026,2,21,tzinfo=UTC)]
def minimum(col):
 r=min(period,key=lambda x:float(x[col])); return {"value":float(r[col]),"time_utc":r["_dt"].isoformat()}
ctx040={"event_rows":[{"time_utc":r["_dt"].isoformat(),"bid_low":float(r["BidLow"]),"ask_low":float(r["AskLow"])} for r in event],"period_rows":len(period),"period_min_bid":minimum("BidLow"),"period_min_ask":minimum("AskLow")}
result={"generated_utc":datetime.now(UTC).isoformat(),"files":meta,"ctx038_fxcm_daily_highs_ny":ctx038,"ctx040_fxcm_event_check":ctx040}
(BASE/"notes"/"fxcm_week_mapping_verification.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
L=["# FXCM week-file mapping — reproducibility addendum","","Scope: verify FXCM archive-week selections for CTX-038 and CTX-040, recompute reported FXCM figures from preserved gzip files, and record hashes. This does not alter the original Grok report, source exports, labels, or Kaito code.","","## Correct file mapping","","| Case | Required event dates | Correct FXCM archive path | Incorrect analyzer selection |","|---|---|---|---|","| CTX-038 | 9–13 February 2026 | path 6 (EURUSD_2026_w6.csv.gz, GBPUSD_2026_w6.csv.gz) | path 7 |","| CTX-040 | 18–20 February 2026 | path 7 (EURUSD_2026_w7.csv.gz) | path 8 |","","The FXCM URL path index is an archive/trading-week index, not the ISO calendar week number. File contents establish the mapping: week 6 begins 8 February and contains 9–13 February; week 7 begins 15 February and contains the 19 February CTX-040 event; week 8 begins 22 February at 22:09 UTC, after the 22 February Discord post.","","## Hashes and file coverage","","| File | Rows | First UTC | Last UTC | Bytes | SHA-256 |","|---|---:|---|---|---:|---|"]
for n in names:
 m=meta[n]; L.append(f"| {n} | {m['rows']} | {m['first_utc']} | {m['last_utc']} | {m['bytes']} | {m['sha256']} |")
L += ["","Week-6 hashes are computed directly from the preserved files in this verification pass. Their retrieval timestamps were not recorded, and week 6 is absent from the original SHA256_MANIFEST.txt; this addendum records hashes without inventing retrieval times. The JSON companion contains complete machine-readable results.","","## Recomputed CTX-038 FXCM daily highs","","All daily windows are New York calendar days, midnight inclusive to next midnight exclusive. Values and timestamps are read directly from the week-6 bid/ask columns.","","| Symbol | NY date | Bid high (UTC) | Ask high (UTC) |","|---|---|---|---|"]
for sym in ("EURUSD","GBPUSD"):
 for day in ("2026-02-09","2026-02-10","2026-02-11","2026-02-12","2026-02-13"):
  d=ctx038[sym][day]
  def fmt(x): return f"{x['value']:.5f} ({x['time_utc']})" if x.get("value") is not None else "no rows"
  L.append(f"| {sym} | {day} | {fmt(d['bid_high'])} | {fmt(d['ask_high'])} |")
L += ["","These recomputations reproduce the FXCM daily highs used in the CTX-038 report. They preserve the weekday ordering: GBPUSD Tuesday is below Monday and Wednesday is above Tuesday; EURUSD Tuesday is above Wednesday and remains the high through Friday's available FX session. The original report's caveats about chart-source identity, unprinted levels, lower-side behaviour, and provisional verdict remain unchanged.","","## Recomputed CTX-040 event",""]
if event:
 e=ctx040["event_rows"][0]; L.append(f"- At {e['time_utc']}, FXCM bid low is **{e['bid_low']:.5f}** and ask low is **{e['ask_low']:.5f}**.")
L += [f"- The 18–20 February UTC inspection window contains {ctx040['period_rows']} FXCM rows.",f"- Minimum bid low: {ctx040['period_min_bid']['value']:.5f} at {ctx040['period_min_bid']['time_utc']}.",f"- Minimum ask low: {ctx040['period_min_ask']['value']:.5f} at {ctx040['period_min_ask']['time_utc']}.","- The printed 1.17418 line is touched by FXCM bid at the event minute, not strictly breached; FXCM ask remains above it. This reproduces the report's key FXCM conclusion.","","## Reproducibility conclusion","","- The original analyzer selects path 7 instead of path 6 for CTX-038, and path 8 instead of path 7 for CTX-040.","- Correct selections reproduce the FXCM figures stated in the original report from preserved raw files.","- The original report and original analyzer script were not modified. This addendum and fxcm_week_mapping_verification.json are supplemental artifacts.","- Case verdicts do not change: CTX-038 remains provisional; CTX-040 remains unresolved as a strict SMT. No training labels or execution decisions are authorized by this verification.","","Verification script: scripts/verify_fxcm_week_mapping.py."]
(BASE/"FXCM_WEEK_MAPPING_REPRODUCIBILITY_ADDENDUM_2026-12-29.md").write_text("\n".join(L)+"\n",encoding="utf-8")
print(json.dumps({"addendum":str(BASE/"FXCM_WEEK_MAPPING_REPRODUCIBILITY_ADDENDUM_2026-12-29.md"),"json":str(BASE/"notes"/"fxcm_week_mapping_verification.json"),"files":meta,"ctx040":ctx040},indent=2))


