//+------------------------------------------------------------------+
//| ResearchTickProbe.mq5 — probe MT5 tick history depth             |
//| For selected years/months, requests a small tick window and      |
//| writes counts/coverage to MQL5/Files/research_tick_probe.csv.    |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.00"
#property script_show_inputs

input string InpSymbols = "EURUSD,GBPUSD,USDCAD,USDJPY,USDCHF,NZDUSD,AUDUSD";
input string InpYears   = "2018,2019,2020,2021,2022,2023,2024,2025,2026";
input string InpMonths  = "1,4,7,10";        // probe months each year
input int    InpDay     = 15;                // day (adjusted to weekday)
input string InpOutFile = "research_tick_probe.csv";

string Trim(string s)
  {
   StringTrimLeft(s);
   StringTrimRight(s);
   return s;
  }

datetime ProbeTime(const int y, const int m)
  {
   MqlDateTime dt;
   dt.year = y; dt.mon = m; dt.day = InpDay; dt.hour = 12; dt.min = 0; dt.sec = 0;
   datetime t = StructToTime(dt);
   TimeToStruct(t, dt);
   while(dt.day_of_week == 0 || dt.day_of_week == 6)
     {
      t += 86400;
      TimeToStruct(t, dt);
     }
   return t;
  }

void OnStart()
  {
   int h = FileOpen(InpOutFile, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
     {
      PrintFormat("ResearchTickProbe: cannot open %s err=%d", InpOutFile, GetLastError());
      return;
     }
   FileWriteString(h, "symbol,year,month,probe_server_time,count,first_tick,last_tick,err\n");

   string syms[], years[], months[];
   int ns = StringSplit(InpSymbols, ',', syms);
   int ny = StringSplit(InpYears, ',', years);
   int nm = StringSplit(InpMonths, ',', months);

   int ok = 0, empty = 0;
   for(int si = 0; si < ns; si++)
     {
      string sym = Trim(syms[si]);
      if(sym == "") continue;
      SymbolSelect(sym, true);
      for(int yi = 0; yi < ny; yi++)
        {
         int y = (int)StringToInteger(Trim(years[yi]));
         if(y <= 0) continue;
         for(int mi = 0; mi < nm; mi++)
           {
            int m = (int)StringToInteger(Trim(months[mi]));
            if(m <= 0) continue;
            datetime from = ProbeTime(y, m);
            datetime to = from + 7200; // 2-hour window
            long from_ms = (long)from * 1000;
            long to_ms = (long)to * 1000;
            MqlTick ticks[];
            ArraySetAsSeries(ticks, false);
            int n = 0, err = 0;
            for(int attempt = 0; attempt < 6; attempt++)
              {
               ResetLastError();
               n = CopyTicksRange(sym, ticks, COPY_TICKS_ALL, from_ms, to_ms);
               err = GetLastError();
               if(n > 0) break;
               Sleep(500);
              }
            string f = "", l = "";
            if(n > 0)
              {
               f = TimeToString(ticks[0].time, TIME_DATE | TIME_SECONDS);
               l = TimeToString(ticks[n - 1].time, TIME_DATE | TIME_SECONDS);
               ok++;
              }
            else
               empty++;
            FileWriteString(h,
               sym + "," + IntegerToString(y) + "," + IntegerToString(m) + "," +
               TimeToString(from, TIME_DATE | TIME_SECONDS) + "," +
               IntegerToString(n) + "," + f + "," + l + "," + IntegerToString(err) + "\n");
           }
        }
     }
   FileClose(h);
   PrintFormat("ResearchTickProbe: done ok_windows=%d empty_windows=%d file=%s", ok, empty, InpOutFile);
  }
//+------------------------------------------------------------------+
