//+------------------------------------------------------------------+
//|  FVG Engine — news calendar adapter & gating (RULES §9)          |
//|  Live: MT5 CalendarValueHistory (server time -> UTC -> NY).      |
//|  Tester: CSV snapshot exported by FVGCalendarExport.mq5          |
//|          (Common\Files\fvg_news.csv).                            |
//+------------------------------------------------------------------+
#ifndef FVG_NEWS_MQH
#define FVG_NEWS_MQH

#include "Types.mqh"
#include "Utils.mqh"
#include "NyTime.mqh"
#include "Sessions.mqh"
#include "Config.mqh"
#include "NewsClass.mqh"

struct NewsEvent
  {
   datetime utc;
   datetime ny;
   string   currency;
   int      kind;
   string   name;
   int      importance;
  };

NewsEvent        g_news[];
int              g_newsCount = 0;
bool             g_newsLoaded = false;
string           g_newsLoadError = "";
ENUM_NEWS_SOURCE g_newsSourceResolved = NEWS_NONE;
int              g_newsReloadDay = 0;

void NewsSwap(NewsEvent &a[], const int i, const int j)
  {
   NewsEvent t = a[i];
   a[i] = a[j];
   a[j] = t;
  }

bool NewsLess(const NewsEvent &a, const NewsEvent &b)
  {
   if(a.utc != b.utc) return a.utc < b.utc;
   int c = StringCompare(a.currency, b.currency);
   if(c != 0) return c < 0;
   return a.kind < b.kind;
  }

void NewsQSort(NewsEvent &a[], const int lo, const int hi)
  {
   if(lo >= hi) return;
   NewsEvent pivot = a[(lo + hi) / 2];
   int i = lo, j = hi;
   while(i <= j)
     {
      while(NewsLess(a[i], pivot)) i++;
      while(NewsLess(pivot, a[j])) j--;
      if(i <= j)
        {
         if(i != j) NewsSwap(a, i, j);
         i++;
         j--;
        }
     }
   if(lo < j) NewsQSort(a, lo, j);
   if(i < hi) NewsQSort(a, i, hi);
  }

void NewsDedupe()
  {
   int n = g_newsCount;
   if(n <= 1) return;
   NewsEvent out[];
   ArrayResize(out, n);
   int m = 0;
   for(int i = 0; i < n; i++)
     {
      if(m > 0)
        {
         NewsEvent p = out[m - 1];
         if(p.utc == g_news[i].utc && p.currency == g_news[i].currency &&
            p.kind == g_news[i].kind)
           {
            if(g_news[i].importance > out[m - 1].importance ||
               (g_news[i].importance == out[m - 1].importance &&
                StringCompare(g_news[i].name, out[m - 1].name) < 0))
               out[m - 1] = g_news[i];
            continue;
           }
        }
      out[m++] = g_news[i];
     }
   ArrayResize(out, m);
   ArrayResize(g_news, m);
   for(int i = 0; i < m; i++) g_news[i] = out[i];
   g_newsCount = m;
  }

bool NewsAddEvent(const datetime utc, const string currency, const int kind,
                  const string name, const int importance)
  {
   if(utc <= 0 || kind == NEWS_KIND_NONE) return false;
   int k = g_newsCount;
   ArrayResize(g_news, k + 1);
   g_news[k].utc = utc;
   g_news[k].ny = UtcToNy(utc);
   g_news[k].currency = UpperStr(currency);
   g_news[k].kind = kind;
   g_news[k].name = name;
   g_news[k].importance = importance;
   g_newsCount = k + 1;
   return true;
  }

int NewsImportanceFromStr(const string s)
  {
   string u = UpperStr(s);
   if(u == "HIGH" || u == "3") return 3;
   if(u == "MODERATE" || u == "MEDIUM" || u == "2") return 2;
   if(u == "LOW" || u == "1") return 1;
   if(u == "NONE" || u == "0") return 0;
   return (int)StringToInteger(s);
  }

// Strip surrounding whitespace and CSV quotes from a parsed field.
string NewsCsvClean(const string v)
  {
   string s = v;
   StringTrimLeft(s);
   StringTrimRight(s);
   int n = StringLen(s);
   while(n >= 2 && StringGetCharacter(s, 0) == '"' && StringGetCharacter(s, n - 1) == '"')
     {
      s = StringSubstr(s, 1, n - 2);
      StringTrimLeft(s);
      StringTrimRight(s);
      n = StringLen(s);
     }
   return s;
  }

// CSV columns: utc_time,currency,importance,event_name,event_id
bool NewsLoadCsv()
  {
   g_newsCount = 0;
   ArrayFree(g_news);
   g_newsLoadError = "";

   // Try the local MQL5/Files (tester sandbox or terminal) first, then Common.
   ResetLastError();
   int h = FileOpen(g_cfg.newsCsvFile, FILE_READ | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
      h = FileOpen(g_cfg.newsCsvFile, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE)
     {
      g_newsLoadError = "cannot open MQL5/Files or Common/Files/" + g_cfg.newsCsvFile +
                        " (err=" + IntegerToString(GetLastError()) + ")";
      return false;
     }

   string header = FileReadString(h);
   StringTrimRight(header);
   StringTrimLeft(header);
   string cols[];
   int nc = StringSplit(header, ',', cols);
   int idxUtc = -1, idxCur = -1, idxImp = -1, idxName = -1, idxCountry = -1, idxKind = -1;
   for(int i = 0; i < nc; i++)
     {
      string c = cols[i];
      StringTrimLeft(c);
      StringTrimRight(c);
      StringToLower(c);
      if(c == "utc_time" || c == "utc") idxUtc = i;
      else if(c == "currency") idxCur = i;
      else if(c == "country") idxCountry = i;
      else if(c == "importance") idxImp = i;
      else if(c == "kind") idxKind = i;
      else if(c == "event_name" || c == "name") idxName = i;
     }
   if(idxUtc < 0 || idxCur < 0 || idxName < 0)
     {
      FileClose(h);
      g_newsLoadError = "bad CSV header (expected utc_time,currency,importance,event_name,event_id)";
      return false;
     }

   int lines = 0;
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      StringTrimRight(line);
      if(line == "") continue;
      string parts[];
      int n = StringSplit(line, ',', parts);
      if(n <= idxUtc || n <= idxCur || n <= idxName) continue;
      string sUtc = NewsCsvClean(parts[idxUtc]);
      string cur = NewsCsvClean(parts[idxCur]);
      string nm = NewsCsvClean(parts[idxName]);
      string ctry = (idxCountry >= 0 && n > idxCountry) ? NewsCsvClean(parts[idxCountry]) : "";
      datetime utc = StringToTime(sUtc);
      if(utc <= 0) continue;
      int imp = (idxImp >= 0 && n > idxImp) ? NewsImportanceFromStr(NewsCsvClean(parts[idxImp])) : 2;
      int kind = NEWS_KIND_NONE;
      if(idxKind >= 0 && n > idxKind)
        {
         string k = UpperStr(NewsCsvClean(parts[idxKind]));
         if(k == "FOMC_DECISION") kind = NEWS_KIND_FOMC_DECISION;
         else if(k == "FOMC_PRESSER") kind = NEWS_KIND_FOMC_PRESSER;
         else if(k == "NFP") kind = NEWS_KIND_NFP;
         else if(k == "CPI") kind = NEWS_KIND_CPI;
         else if(k == "PPI") kind = NEWS_KIND_PPI;
        }
      if(kind == NEWS_KIND_NONE)
         kind = NewsKindFromName(nm, cur, ctry);
      if(kind == NEWS_KIND_NONE) continue;
      if(NewsAddEvent(utc, cur, kind, nm, imp)) lines++;
     }
   FileClose(h);

   if(g_newsCount > 1)
     {
      NewsQSort(g_news, 0, g_newsCount - 1);
      NewsDedupe();
     }
   if(g_newsCount <= 0)
     {
      g_newsLoadError = "CSV contained no high-impact events";
      return false;
     }
   return true;
  }

// Live MT5 calendar, range in server time, converted to UTC inside.
bool NewsLoadLive()
  {
   g_newsCount = 0;
   ArrayFree(g_news);
   g_newsLoadError = "";

   datetime nowSrv = TimeTradeServer();
   datetime fromSrv = nowSrv - 5 * 86400;
   datetime toSrv = nowSrv + 14 * 86400;
   int chunkDays = 7;
   int chunks = 0;
   for(datetime a = fromSrv; a < toSrv; a += (datetime)(chunkDays * 86400))
     {
      datetime b = a + (datetime)(chunkDays * 86400);
      if(b > toSrv) b = toSrv;
      MqlCalendarValue vals[];
      ResetLastError();
      int n = CalendarValueHistory(vals, a, b);
      int err = GetLastError();
      if(n < 0)
        {
         g_newsLoadError = "CalendarValueHistory error " + IntegerToString(err);
         return false;
        }
      chunks++;
      for(int i = 0; i < n; i++)
        {
         MqlCalendarEvent ev;
         if(!CalendarEventById(vals[i].event_id, ev)) continue;
         MqlCalendarCountry ctry;
         string cur = "", ccode = "";
         if(CalendarCountryById(ev.country_id, ctry))
           {
            cur = ctry.currency;
            ccode = ctry.code;
           }
         int kind = NewsKindFromName(ev.name, cur, ccode);
         if(kind == NEWS_KIND_NONE) continue;
         datetime utc = ServerToUtc(vals[i].time);
         NewsAddEvent(utc, cur, kind, ev.name, (int)ev.importance);
        }
     }
   if(g_newsCount > 1)
     {
      NewsQSort(g_news, 0, g_newsCount - 1);
      NewsDedupe();
     }
   if(g_newsCount <= 0)
     {
      g_newsLoadError = "live calendar returned no high-impact events in range";
      return false;
     }
   return true;
  }

string NewsSourceName(const ENUM_NEWS_SOURCE s)
  {
   switch(s)
     {
      case NEWS_AUTO: return "AUTO";
      case NEWS_NONE: return "NONE";
      case NEWS_LIVE: return "LIVE";
      case NEWS_CSV:  return "CSV";
     }
   return "?";
  }

bool NewsInit()
  {
   g_newsCount = 0;
   ArrayFree(g_news);
   g_newsLoaded = false;
   g_newsLoadError = "";

   ENUM_NEWS_SOURCE src = g_cfg.newsSource;
   if(src == NEWS_AUTO)
      src = MQLInfoInteger(MQL_TESTER) ? NEWS_CSV : NEWS_LIVE;
   g_newsSourceResolved = src;

   if(src == NEWS_NONE)
     {
      g_newsLoaded = true;
      Print("FVGNews: disabled (source=NONE)");
      return true;
     }

   bool ok = false;
   if(src == NEWS_CSV) ok = NewsLoadCsv();
   else                ok = NewsLoadLive();

   if(src == NEWS_LIVE)
      g_newsReloadDay = NyDayKey(UtcToNy(ServerToUtc(TimeTradeServer())));

   g_newsLoaded = ok;
   if(!ok)
     {
      PrintFormat("FVGNews: load FAILED source=%s err=%s failMode=%s",
                  NewsSourceName(src), g_newsLoadError,
                  g_cfg.newsFailMode == NEWS_FAIL_CLOSED ? "fail_closed" : "fail_open");
      return false;
     }
   PrintFormat("FVGNews: loaded %d events source=%s range=%s..%s",
               g_newsCount, NewsSourceName(src),
               TimeToString(g_news[0].ny, TIME_DATE | TIME_MINUTES),
               TimeToString(g_news[g_newsCount - 1].ny, TIME_DATE | TIME_MINUTES));
   return true;
  }

// Live calendar refresh once per NY day (data window extends 14 days ahead,
// so a failed refresh keeps the previous snapshot usable).
void NewsMaybeReload()
  {
   if(g_newsSourceResolved != NEWS_LIVE) return;
   int dayKey = NyDayKey(UtcToNy(ServerToUtc(TimeTradeServer())));
   if(dayKey == g_newsReloadDay) return;
   g_newsReloadDay = dayKey;
   NewsEvent backup[];
   int bn = g_newsCount;
   ArrayResize(backup, bn);
   for(int i = 0; i < bn; i++) backup[i] = g_news[i];
   bool hadData = g_newsLoaded;
   if(!NewsLoadLive())
     {
      ArrayResize(g_news, bn);
      for(int i = 0; i < bn; i++) g_news[i] = backup[i];
      g_newsCount = bn;
      g_newsLoaded = hadData;
      PrintFormat("FVGNews: live reload failed, keeping previous %d events (%s)",
                  bn, g_newsLoadError);
      return;
     }
   g_newsLoaded = true;
   PrintFormat("FVGNews: live reload ok, %d events", g_newsCount);
  }

int NewsLowerBoundUtc(const datetime utc)
  {
   int lo = 0, hi = g_newsCount;
   while(lo < hi)
     {
      int mid = (lo + hi) / 2;
      if(g_news[mid].utc < utc) lo = mid + 1;
      else hi = mid;
     }
   return lo;
  }

// [lo, hi) index range of events whose NY date equals the NY date of nyDay.
void NewsDayRange(const datetime nyDay, int &lo, int &hi)
  {
   lo = 0; hi = 0;
   if(g_newsCount <= 0) return;
   datetime dayStartNy = NyDayStart(nyDay);
   datetime nextStartNy = (datetime)((long)dayStartNy + 86400);
   datetime utcFrom = NyToUtc(dayStartNy);
   datetime utcTo = NyToUtc(nextStartNy);
   lo = NewsLowerBoundUtc(utcFrom);
   hi = NewsLowerBoundUtc(utcTo);
   if(lo < 0) lo = 0;
   if(hi > g_newsCount) hi = g_newsCount;
  }

bool NewsEventAppliesToSymbol(const string sym, const NewsEvent &ev)
  {
   if(StringLen(ev.currency) == 0) return true;
   return SymbolHasCurrency(sym, ev.currency);
  }

// Compact "NFP@08:30;CPI@08:30" list of relevant events for the NY day.
string NewsDayEventsStr(const string sym, const datetime nyTime)
  {
   if(!g_newsLoaded || g_newsCount <= 0 || g_newsSourceResolved == NEWS_NONE) return "";
   int lo, hi;
   NewsDayRange(nyTime, lo, hi);
   string out = "";
   for(int i = lo; i < hi; i++)
     {
      if(!NewsEventAppliesToSymbol(sym, g_news[i])) continue;
      MqlDateTime dt;
      TimeToStruct(g_news[i].ny, dt);
      string t = StringFormat("%02d:%02d", dt.hour, dt.min);
      string label = NewsKindName(g_news[i].kind);
      if(g_news[i].currency != "USD" && g_news[i].currency != "")
         label = g_news[i].currency + "_" + label;
      if(StringFind(out, label + "@" + t) >= 0) continue;
      if(out != "") out += ";";
      out += label + "@" + t;
     }
   return out;
  }

bool NewsIsFomcDayForSymbol(const string sym, const datetime nyTime)
  {
   if(!g_newsLoaded || g_newsSourceResolved == NEWS_NONE) return false;
   int lo, hi;
   NewsDayRange(nyTime, lo, hi);
   for(int i = lo; i < hi; i++)
     {
      if(!NewsEventAppliesToSymbol(sym, g_news[i])) continue;
      if(IsFomcKind(g_news[i].kind)) return true;
     }
   return false;
  }

int NewsAddUniqueMinute(int &mins[], int &kinds[], int &count, const int minute, const int kind)
  {
   for(int i = 0; i < count; i++)
     {
      if(mins[i] == minute)
        {
         // keep kind precedence: FOMC/NFP/CPI/PPI informational only
         if(kinds[i] == NEWS_KIND_NONE) kinds[i] = kind;
         return 0;
        }
     }
   if(count >= 64) return 0;
   mins[count] = minute;
   kinds[count] = kind;
   count++;
   return 1;
  }

// Combined session + news gate for a new entry at nyTime (RULES §8, §9).
// Does NOT check daily limits / account occupancy (caller does).
bool NewsEntryAllowed(const string sym, const datetime nyTime, const bool dayWin,
                      string &reason, string &detail)
  {
   reason = "OK";
   detail = "";
   if(g_newsSourceResolved == NEWS_NONE)
      return true;

   if(!g_newsLoaded)
     {
      detail = g_newsLoadError;
      if(g_cfg.newsFailMode == NEWS_FAIL_OPEN)
        {
         reason = "NEWS_FAIL_OPEN";
         return true;
        }
      reason = "NEWS_UNAVAILABLE";
      return false;
     }

   detail = NewsDayEventsStr(sym, nyTime);
   int minOfDay = NyMinutesOfDay(nyTime);

   // --- gather today's relevant high-impact events
   int fpMins[], fpKinds[], nFp = 0;   // NFP / CPI
   int ppiMins[], ppiKinds[], nPpi = 0;
   ArrayResize(fpMins, 64); ArrayResize(fpKinds, 64);
   ArrayResize(ppiMins, 64); ArrayResize(ppiKinds, 64);
   bool fomcDay = false;
   int lo, hi;
   NewsDayRange(nyTime, lo, hi);
   for(int i = lo; i < hi; i++)
     {
      if(!NewsEventAppliesToSymbol(sym, g_news[i])) continue;
      int kind = g_news[i].kind;
      int m = NyMinutesOfDay(g_news[i].ny);
      if(IsFomcKind(kind)) fomcDay = true;
      if(kind == NEWS_KIND_NFP || kind == NEWS_KIND_CPI)
         NewsAddUniqueMinute(fpMins, fpKinds, nFp, m, kind);
      if(kind == NEWS_KIND_PPI)
         NewsAddUniqueMinute(ppiMins, ppiKinds, nPpi, m, kind);
     }

   // --- session base
   bool regular = InRegularEntryWindow(minOfDay, g_cfg.sessionEndInclusive);
   bool fomcWin = (minOfDay >= g_cfg.fomcStartMin && minOfDay < g_cfg.fomcEndMin);
   if(fomcDay)
     {
      if(regular)
        {
         if(!g_cfg.fomcMorningAllowed)
           {
            reason = "FOMC_MORNING_DISABLED";
            return false;
           }
        }
      else if(fomcWin)
        {
         if(g_cfg.fomcSkipIfDayWin && dayWin)
           {
            reason = "FOMC_DAY_WON";
            return false;
           }
        }
      else
        {
         reason = (minOfDay >= MIN_TRADE_END && minOfDay < g_cfg.fomcStartMin)
                  ? "FOMC_BLACKOUT" : "OUTSIDE_SESSION";
         return false;
        }
     }
   else
     {
      if(!regular)
        {
         reason = "OUTSIDE_SESSION";
         return false;
        }
     }

   // --- NFP / CPI rules (RULES §9.2)
   if(nFp > 0)
     {
      int firstMin = 1439;
      for(int i = 0; i < nFp; i++)
         if(fpMins[i] < firstMin) firstMin = fpMins[i];
      for(int i = 0; i < nFp; i++)
        {
         int r = fpMins[i];
         if(minOfDay >= r - g_cfg.newsPreCloseMin && minOfDay < r + g_cfg.newsPostDelayMin)
           {
            reason = "NEWS_NFP_CPI_BLACKOUT";
            detail = NewsKindName(fpKinds[i]) + "@" + StringFormat("%02d:%02d", r / 60, r % 60) + ";" + detail;
            return false;
           }
        }
      if(minOfDay < firstMin)
        {
         if(!(minOfDay >= g_cfg.nfpCpiPreStartMin && minOfDay < g_cfg.nfpCpiPreEndMin))
           {
            reason = "NEWS_PRE_NFP_CPI_WINDOW";
            return false;
           }
        }
     }

   // --- PPI rules (RULES §9.4): no entries in the hour before release
   for(int i = 0; i < nPpi; i++)
     {
      int r = ppiMins[i];
      if(minOfDay >= r - g_cfg.ppiPreBlockMin && minOfDay < r + g_cfg.newsPostDelayMin)
        {
         reason = "NEWS_PPI_BLOCK";
         detail = "PPI@" + StringFormat("%02d:%02d", r / 60, r % 60) + ";" + detail;
         return false;
        }
     }

   return true;
  }

// True while post-release M1/M1 entries are the active entry model
// (NFP/CPI/PPI day, from release + postDelay for postNewsM1Minutes).
bool NewsPostM1Active(const string sym, const datetime nyTime)
  {
   if(!g_newsLoaded || g_newsSourceResolved == NEWS_NONE) return false;
   int minOfDay = NyMinutesOfDay(nyTime);
   int lo, hi;
   NewsDayRange(nyTime, lo, hi);
   for(int i = lo; i < hi; i++)
     {
      if(!NewsEventAppliesToSymbol(sym, g_news[i])) continue;
      int kind = g_news[i].kind;
      if(kind != NEWS_KIND_NFP && kind != NEWS_KIND_CPI && kind != NEWS_KIND_PPI) continue;
      int r = NyMinutesOfDay(g_news[i].ny);
      if(minOfDay >= r + g_cfg.newsPostDelayMin &&
         minOfDay < r + g_cfg.newsPostDelayMin + g_cfg.postNewsM1Minutes)
         return true;
     }
   return false;
  }

// True when an open position must be closed at market now (RULES §9.2, §9.3).
bool NewsFlatRequired(const string sym, const datetime nowNy, const datetime openNy,
                      string &reason, string &detail)
  {
   reason = "";
   detail = "";
   if(!g_newsLoaded || g_newsSourceResolved == NEWS_NONE) return false;
   int lo, hi;
   NewsDayRange(nowNy, lo, hi);
   bool fomcDay = false;
   for(int i = lo; i < hi; i++)
     {
      if(!NewsEventAppliesToSymbol(sym, g_news[i])) continue;
      int kind = g_news[i].kind;
      if(IsFomcKind(kind)) fomcDay = true;

      // NFP/CPI: close at market T-preClose for positions opened before release
      if(kind == NEWS_KIND_NFP || kind == NEWS_KIND_CPI)
        {
         datetime rel = g_news[i].ny;
         if(openNy < rel && nowNy >= (datetime)((long)rel - g_cfg.newsPreCloseMin * 60))
           {
            reason = (kind == NEWS_KIND_NFP) ? "NEWS_NFP_PRE" : "NEWS_CPI_PRE";
            detail = NewsKindName(kind) + "@" +
                     TimeToString(rel, TIME_MINUTES | TIME_SECONDS);
            return true;
           }
        }
     }
   if(fomcDay)
     {
      datetime dayStart = NyDayStart(nowNy);
      datetime flatAt = (datetime)((long)dayStart + (long)g_cfg.fomcFlatBeforeMin * 60);
      if(openNy < flatAt && nowNy >= flatAt)
        {
         reason = "NEWS_FOMC_FLAT";
         detail = "FOMC flat before " + StringFormat("%02d:%02d",
                  g_cfg.fomcFlatBeforeMin / 60, g_cfg.fomcFlatBeforeMin % 60);
         return true;
        }
     }
   return false;
  }

#endif // FVG_NEWS_MQH
