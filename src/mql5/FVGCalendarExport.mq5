//+------------------------------------------------------------------+
//|                                          FVGCalendarExport.mq5   |
//|  Script: export MQL5 economic-calendar events classified as      |
//|  FOMC / NFP / CPI / PPI into MQL5/Files/fvg_news.csv for the     |
//|  Strategy Tester CSV news adapter (RULES §9).                    |
//|  Run on the live/demo terminal (not in the Strategy Tester).     |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.00"
#property script_show_inputs

#include "fvg/Types.mqh"
#include "fvg/Utils.mqh"
#include "fvg/NyTime.mqh"
#include "fvg/NewsClass.mqh"

input string InpFromNyDate         = "2022.01.01"; // NY date start (inclusive)
input string InpToNyDate           = "2027.01.01"; // NY date end (exclusive)
input string InpCurrencies         = "USD,EUR,GBP,CAD,JPY,CHF,NZD,AUD"; // relevant currencies
input int    InpServerStdOffsetMin = 120;          // broker server offset (winter, minutes)
input bool   InpServerEuDst        = true;         // broker server follows EU DST
input string InpOutFile            = "fvg_news.csv";
input bool   InpDumpAll            = false;        // also dump every calendar event for the listed currencies
input string InpDumpAllFile        = "fvg_news_raw.csv";

struct CalRow
  {
   datetime utc;
   string   currency;
   string   country;
   int      kind;
   string   name;
   int      importance;
   long     eventId;
  };

CalRow g_rows[];
int    g_rowCount = 0;
CalRow g_allRows[];
int    g_allRowCount = 0;

void AddRow(const datetime utc, const string cur, const string country, const int kind,
            const string name, const int importance, const long eventId)
  {
   if(utc <= 0 || kind == NEWS_KIND_NONE) return;
   int k = g_rowCount;
   ArrayResize(g_rows, k + 1);
   g_rows[k].utc = utc;
   g_rows[k].currency = UpperStr(cur);
   g_rows[k].country = UpperStr(country);
   g_rows[k].kind = kind;
   g_rows[k].name = name;
   g_rows[k].importance = importance;
   g_rows[k].eventId = eventId;
   g_rowCount = k + 1;
  }

void AddAllRow(const datetime utc, const string cur, const string country, const int kind,
               const string name, const int importance, const long eventId)
  {
   if(utc <= 0) return;
   int k = g_allRowCount;
   ArrayResize(g_allRows, k + 1);
   g_allRows[k].utc = utc;
   g_allRows[k].currency = UpperStr(cur);
   g_allRows[k].country = UpperStr(country);
   g_allRows[k].kind = kind;
   g_allRows[k].name = name;
   g_allRows[k].importance = importance;
   g_allRows[k].eventId = eventId;
   g_allRowCount = k + 1;
  }

void SwapRow(const int i, const int j)
  {
   CalRow t = g_rows[i];
   g_rows[i] = g_rows[j];
   g_rows[j] = t;
  }

// Full key order (utc, currency, kind) so same-key rows are contiguous
// even when several currencies share the same release timestamp.
bool RowLess(const CalRow &a, const CalRow &b)
  {
   if(a.utc != b.utc) return a.utc < b.utc;
   int c = StringCompare(a.currency, b.currency);
   if(c != 0) return c < 0;
   return a.kind < b.kind;
  }

void SortRows(const int lo, const int hi)
  {
   if(lo >= hi) return;
   CalRow pivot = g_rows[(lo + hi) / 2];
   int i = lo, j = hi;
   while(i <= j)
     {
      while(RowLess(g_rows[i], pivot)) i++;
      while(RowLess(pivot, g_rows[j])) j--;
      if(i <= j)
        {
         if(i != j) SwapRow(i, j);
         i++;
         j--;
        }
     }
   if(lo < j) SortRows(lo, j);
   if(i < hi) SortRows(i, hi);
  }

void DedupeRows()
  {
   if(g_rowCount <= 1) return;
   CalRow out[];
   ArrayResize(out, g_rowCount);
   int m = 0;
   for(int i = 0; i < g_rowCount; i++)
     {
      if(m > 0)
        {
         if(out[m - 1].utc == g_rows[i].utc &&
            out[m - 1].currency == g_rows[i].currency &&
            out[m - 1].kind == g_rows[i].kind)
           {
            // Keep the highest-importance variant; tie-break by name for deterministic labels/logs.
            if(g_rows[i].importance > out[m - 1].importance ||
               (g_rows[i].importance == out[m - 1].importance &&
                StringCompare(g_rows[i].name, out[m - 1].name) < 0))
               out[m - 1] = g_rows[i];
            continue;
           }
        }
      out[m++] = g_rows[i];
     }
   ArrayFree(g_rows);
   ArrayResize(g_rows, m);
   for(int i = 0; i < m; i++) g_rows[i] = out[i];
   g_rowCount = m;
  }

bool CurrencyListed(const string cur, const string list)
  {
   if(list == "") return true;
   string wrapped = "," + list + ",";
   string needle = "," + cur + ",";
   return (StringFind(wrapped, needle) >= 0);
  }

string SanitizeName(const string s)
  {
   string out = "";
   int n = StringLen(s);
   for(int i = 0; i < n; i++)
     {
      ushort c = StringGetCharacter(s, i);
      if(c == ',' || c == '"' || c == '\r' || c == '\n') c = ' ';
      if(c < 32 || c > 126) c = '?';
      out += ShortToString(c);
     }
   StringTrimLeft(out);
   StringTrimRight(out);
   return out;
  }

bool HasPresserWithin(const string cur, const datetime fromUtc, const datetime toUtc)
  {
   for(int i = 0; i < g_rowCount; i++)
     {
      if(g_rows[i].currency != cur || g_rows[i].kind != NEWS_KIND_FOMC_PRESSER) continue;
      if(g_rows[i].utc >= fromUtc && g_rows[i].utc <= toUtc) return true;
     }
   return false;
  }

void OnStart()
  {
   NyTimeInit(InpServerStdOffsetMin, InpServerEuDst);

   datetime fromNy = StringToTime(InpFromNyDate);
   datetime toNy = StringToTime(InpToNyDate);
   if(fromNy <= 0 || toNy <= fromNy)
     {
      PrintFormat("FVGCalendarExport: invalid date range '%s' .. '%s'",
                  InpFromNyDate, InpToNyDate);
      return;
     }
   datetime fromSrv = UtcToServer(NyToUtc(fromNy));
   datetime toSrv = UtcToServer(NyToUtc(toNy));
   string curList = UpperStr(InpCurrencies);

   PrintFormat("FVGCalendarExport: server range %s .. %s (NY %s .. %s)",
               TimeToString(fromSrv, TIME_DATE | TIME_MINUTES),
               TimeToString(toSrv, TIME_DATE | TIME_MINUTES),
               TimeToString(fromNy, TIME_DATE), TimeToString(toNy, TIME_DATE));

   int chunks = 0, totalValues = 0;
   long chunkSec = 30 * 86400;
   for(long a = (long)fromSrv; a < (long)toSrv; a += chunkSec)
     {
      datetime b = (datetime)(a + chunkSec);
      if((long)b > (long)toSrv) b = toSrv;
      MqlCalendarValue vals[];
      ResetLastError();
      int n = CalendarValueHistory(vals, (datetime)a, b);
      if(n < 0)
        {
         PrintFormat("FVGCalendarExport: CalendarValueHistory failed for %s..%s err=%d",
                     TimeToString((datetime)a), TimeToString(b), GetLastError());
         continue;
        }
      chunks++;
      totalValues += n;
      for(int i = 0; i < n; i++)
        {
         MqlCalendarEvent ev;
         if(!CalendarEventById(vals[i].event_id, ev)) continue;
         MqlCalendarCountry ctry;
         string cur = "", ccode = "";
         if(CalendarCountryById(ev.country_id, ctry))
           {
            cur = UpperStr(ctry.currency);
            ccode = UpperStr(ctry.code);
           }
         if(cur == "" || !CurrencyListed(cur, curList)) continue;
         int kind = NewsKindFromName(ev.name, cur, ccode);
         // Calendar returns trade-server timestamps; convert to real UTC.
         datetime utc = ServerToUtc(vals[i].time);
         if(InpDumpAll) AddAllRow(utc, cur, ccode, kind, SanitizeName(ev.name), (int)ev.importance, ev.id);
         if(kind == NEWS_KIND_NONE) continue;
         AddRow(utc, cur, ccode, kind, SanitizeName(ev.name), (int)ev.importance, ev.id);
        }
     }

   // Synthesize the FOMC press conference (decision + 30 min) when the
   // calendar has no explicit presser event nearby.
   int decisions = g_rowCount;
   for(int i = 0; i < decisions; i++)
     {
      if(g_rows[i].kind != NEWS_KIND_FOMC_DECISION) continue;
      datetime d = g_rows[i].utc;
      string cur = g_rows[i].currency;
      if(HasPresserWithin(cur, d, (datetime)((long)d + 120 * 60))) continue;
      AddRow((datetime)((long)d + 30 * 60), cur, g_rows[i].country, NEWS_KIND_FOMC_PRESSER,
             "FOMC Press Conference (synthesized)", 3, 0);
     }

   if(g_rowCount > 0) SortRows(0, g_rowCount - 1);
   DedupeRows();

   int h = FileOpen(InpOutFile, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("FVGCalendarExport: cannot open %s (err=%d)", InpOutFile, GetLastError());
      return;
     }
   FileWriteString(h, "utc_time,ny_time,server_time,currency,country,importance,kind,event_name,event_id\n");
   for(int i = 0; i < g_rowCount; i++)
     {
      datetime utc = g_rows[i].utc;
      datetime ny = UtcToNy(utc);
      datetime srv = UtcToServer(utc);
      string line = "";
      line += CsvField(TimeToString(utc, TIME_DATE | TIME_SECONDS)) + ",";
      line += CsvField(TimeToString(ny, TIME_DATE | TIME_SECONDS)) + ",";
      line += CsvField(TimeToString(srv, TIME_DATE | TIME_SECONDS)) + ",";
      line += CsvField(g_rows[i].currency) + ",";
      line += CsvField(g_rows[i].country) + ",";
      line += CsvField(g_rows[i].importance) + ",";
      line += CsvField(NewsKindName(g_rows[i].kind)) + ",";
      line += CsvField(g_rows[i].name) + ",";
      line += CsvField(g_rows[i].eventId) + "\n";
      FileWriteString(h, line);
     }
   FileClose(h);

   if(InpDumpAll)
     {
      int hr = FileOpen(InpDumpAllFile, FILE_WRITE | FILE_TXT | FILE_ANSI);
      if(hr == INVALID_HANDLE)
         PrintFormat("FVGCalendarExport: cannot open %s (err=%d)", InpDumpAllFile, GetLastError());
      else
        {
         FileWriteString(hr, "utc_time,currency,country,importance,kind,event_name,event_id\n");
         for(int i = 0; i < g_allRowCount; i++)
           {
            string line = "";
            line += CsvField(TimeToString(g_allRows[i].utc, TIME_DATE | TIME_SECONDS)) + ",";
            line += CsvField(g_allRows[i].currency) + ",";
            line += CsvField(g_allRows[i].country) + ",";
            line += CsvField(g_allRows[i].importance) + ",";
            line += CsvField(NewsKindName(g_allRows[i].kind)) + ",";
            line += CsvField(g_allRows[i].name) + ",";
            line += CsvField(g_allRows[i].eventId) + "\n";
            FileWriteString(hr, line);
           }
         FileClose(hr);
         PrintFormat("FVGCalendarExport: raw dump %d events to %s", g_allRowCount, InpDumpAllFile);
        }
     }

   PrintFormat("FVGCalendarExport: wrote %d classified events from %d values in %d chunks to %s",
               g_rowCount, totalValues, chunks, InpOutFile);
   int cFomc = 0, cPress = 0, cNfp = 0, cCpi = 0, cPpi = 0;
   for(int i = 0; i < g_rowCount; i++)
     {
      if(g_rows[i].kind == NEWS_KIND_FOMC_DECISION) cFomc++;
      else if(g_rows[i].kind == NEWS_KIND_FOMC_PRESSER) cPress++;
      else if(g_rows[i].kind == NEWS_KIND_NFP) cNfp++;
      else if(g_rows[i].kind == NEWS_KIND_CPI) cCpi++;
      else if(g_rows[i].kind == NEWS_KIND_PPI) cPpi++;
     }
   PrintFormat("FVGCalendarExport: FOMC=%d presser=%d NFP=%d CPI=%d PPI=%d",
               cFomc, cPress, cNfp, cCpi, cPpi);
   if(g_rowCount > 0)
      PrintFormat("FVGCalendarExport: range NY %s .. %s",
                  TimeToString(UtcToNy(g_rows[0].utc), TIME_DATE | TIME_MINUTES),
                  TimeToString(UtcToNy(g_rows[g_rowCount - 1].utc), TIME_DATE | TIME_MINUTES));
  }
//+------------------------------------------------------------------+
