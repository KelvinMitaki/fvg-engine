//+------------------------------------------------------------------+
//| ResearchBarExport.mq5 — export closed bars for offline research  |
//| Writes MQL5/Files/<prefix>_<symbol>_<tf>.csv for each symbol     |
//| and timeframe. Columns:                                          |
//|   time_server,time_ny,open,high,low,close,tick_volume,spread,   |
//|   real_volume                                                    |
//| Run headlessly (StartUp script) or attach once on a demo chart.  |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.00"
#property script_show_inputs

#include "fvg/Utils.mqh"
#include "fvg/NyTime.mqh"

input string InpSymbols         = "EURUSD,GBPUSD,USDCAD,USDJPY,USDCHF,NZDUSD,AUDUSD";
input string InpTimeframes      = "D1,H4,H1,M5";
input string InpFromDate        = "2022.01.01"; // server open time (inclusive)
input string InpToDate          = "2026.12.26"; // server open time (exclusive)
input int    InpServerStdOffsetMin = 120;       // broker server winter offset (minutes)
input bool   InpServerEuDst     = true;         // broker server follows EU DST
input string InpOutPrefix       = "research_bars";

ENUM_TIMEFRAMES ParseTf(const string s)
  {
   if(s == "M1")  return PERIOD_M1;
   if(s == "M5")  return PERIOD_M5;
   if(s == "M15") return PERIOD_M15;
   if(s == "M30") return PERIOD_M30;
   if(s == "H1")  return PERIOD_H1;
   if(s == "H2")  return PERIOD_H2;
   if(s == "H3")  return PERIOD_H3;
   if(s == "H4")  return PERIOD_H4;
   if(s == "D1")  return PERIOD_D1;
   if(s == "W1")  return PERIOD_W1;
   return PERIOD_CURRENT;
  }

string TrimStr(const string s)
  {
   string out = s;
   StringTrimLeft(out);
   StringTrimRight(out);
   return out;
  }

bool ExportOne(const string sym, const string tfName, const ENUM_TIMEFRAMES tf,
               const datetime from, const datetime to)
  {
   if(!SymbolSelect(sym, true))
     {
      PrintFormat("ResearchBarExport: SymbolSelect failed %s err=%d", sym, GetLastError());
      return false;
     }
   // Touch the series first so the terminal loads history if needed.
   MqlRates warm[];
   ArraySetAsSeries(warm, false);
   CopyRates(sym, tf, 0, 1, warm);

   MqlRates rates[];
   ArraySetAsSeries(rates, false);
   int n = CopyRates(sym, tf, from, to, rates);
   for(int attempt = 0; attempt < 20 && n <= 0; attempt++)
     {
      Sleep(500);
      n = CopyRates(sym, tf, from, to, rates);
     }
   if(n <= 0)
     {
      PrintFormat("ResearchBarExport: no bars %s %s from=%s to=%s err=%d",
                  sym, tfName, TimeToString(from, TIME_DATE), TimeToString(to, TIME_DATE),
                  GetLastError());
      return false;
     }

   string outFile = InpOutPrefix + "_" + sym + "_" + tfName + ".csv";
   int h = FileOpen(outFile, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("ResearchBarExport: cannot open %s err=%d", outFile, GetLastError());
      return false;
     }

   int digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   FileWriteString(h, "time_server,time_ny,open,high,low,close,tick_volume,spread,real_volume\n");
   for(int i = 0; i < n; i++)
     {
      FileWriteString(h,
                      TimeToString(rates[i].time, TIME_DATE | TIME_SECONDS) + "," +
                      TimeToString(ServerToNy(rates[i].time), TIME_DATE | TIME_SECONDS) + "," +
                      DoubleToString(rates[i].open, digits) + "," +
                      DoubleToString(rates[i].high, digits) + "," +
                      DoubleToString(rates[i].low, digits) + "," +
                      DoubleToString(rates[i].close, digits) + "," +
                      (string)rates[i].tick_volume + "," +
                      (string)rates[i].spread + "," +
                      (string)rates[i].real_volume + "\n");
     }
   FileClose(h);

   PrintFormat("ResearchBarExport: %s %s bars=%d %s .. %s -> %s",
               sym, tfName, n,
               TimeToString(rates[0].time, TIME_DATE | TIME_MINUTES),
               TimeToString(rates[n - 1].time, TIME_DATE | TIME_MINUTES),
               outFile);
   return true;
  }

void OnStart()
  {
   NyTimeInit(InpServerStdOffsetMin, InpServerEuDst);
   datetime from = StringToTime(InpFromDate);
   datetime to = StringToTime(InpToDate);
   if(from <= 0 || to <= from)
     {
      PrintFormat("ResearchBarExport: invalid range '%s' .. '%s'", InpFromDate, InpToDate);
      return;
     }

   string symbols[];
   string tfs[];
   int nSym = StringSplit(InpSymbols, ',', symbols);
   int nTf = StringSplit(InpTimeframes, ',', tfs);
   int exported = 0, failed = 0;

   for(int si = 0; si < nSym; si++)
     {
      string sym = UpperStr(TrimStr(symbols[si]));
      if(sym == "") continue;
      for(int ti = 0; ti < nTf; ti++)
        {
         string tfName = UpperStr(TrimStr(tfs[ti]));
         if(tfName == "") continue;
         ENUM_TIMEFRAMES tf = ParseTf(tfName);
         if(tf == PERIOD_CURRENT)
           {
            PrintFormat("ResearchBarExport: unknown timeframe '%s'", tfName);
            failed++;
            continue;
           }
         if(ExportOne(sym, tfName, tf, from, to))
            exported++;
         else
            failed++;
        }
     }
   PrintFormat("ResearchBarExport: done exported=%d failed=%d", exported, failed);
  }
//+------------------------------------------------------------------+
