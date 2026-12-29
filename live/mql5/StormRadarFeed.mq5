//+------------------------------------------------------------------+
//| StormRadarFeed.mq5 — read-only live feed/service for Storm Radar |
//| Exports quotes, symbol specs, M1 bars, high-impact news calendar |
//| to MQL5/Files/StormRadar/. No trading / no order placement.     |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.00"
#property description "Read-only Storm Radar feed: quotes, specs, M1 bars, news."
#property strict

//--- inputs
input string InpOutSubdir          = "StormRadar";
input string InpSymbolMap          = "EURUSD:EURUSD;GBPUSD:GBPUSD;USDJPY:USDJPY;USDCAD:USDCAD;USDCHF:USDCHF;AUDUSD:AUDUSD;NZDUSD:NZDUSD;US30:US30;US100:NAS100|NAS100.cash|USTEC;US500:US500;US2000:US2000;USOIL:SpotCrude|Crude-F;GOLD:XAUUSD;SILVER:XAGUSD;PLATINUM:XPTUSD";
input string InpHistoryFrom         = "2024.01.01";
input int    InpTimerSeconds       = 1;
input int    InpSpecRefreshSeconds = 60;
input int    InpHistoryRetrySeconds= 3;
input int    InpHistoryMaxRetries  = 20;
input int    InpNewsRefreshMinutes = 10;
input int    InpNewsPastDays       = 7;
input int    InpNewsFutureDays     = 14;
input int    InpServerStdOffsetMin = 120;
input bool   InpServerEuDst        = true;
input bool   InpAutoHistory        = true;

#define MAX_SYMS 32
#define SEC_DAY  86400
#define SEC_HOUR 3600
#define BAR_BLOCK 50000

// Fixed 56-byte binary bar record (little-endian):
// <q 4d q i i> = time_server, open, high, low, close, tick_volume, spread, pad
struct SrBar
  {
   long     time;
   double   open;
   double   high;
   double   low;
   double   close;
   long     volume;
   int      spread;
   int      pad;
  };

//--- symbol map
string   g_logical[MAX_SYMS];
string   g_broker[MAX_SYMS];
bool     g_found[MAX_SYMS];
datetime g_last_written[MAX_SYMS];
bool     g_ready[MAX_SYMS];
bool     g_seed_queued[MAX_SYMS];
int      g_nsym = 0;

//--- seeding state
int      g_seed_queue[MAX_SYMS];
int      g_seed_qhead = 0, g_seed_qtail = 0;
int      g_seed_active = -1;
int      g_hist_handle = INVALID_HANDLE;
datetime g_seed_from = 0, g_seed_to = 0, g_seed_last_time = 0;
string   g_seed_tmp = "", g_seed_final = "";
int      g_seed_retries = 0;
datetime g_seed_next_retry = 0;
int      g_hist_done = 0, g_hist_errors = 0;
string   g_hist_current = "";
string   g_last_error = "";
string   g_news_error = "";
datetime g_last_news_utc = 0;
datetime g_last_spec_written = 0;
ulong    g_timer_count = 0;
long     g_srv_std_offset_sec = 7200;
bool     g_srv_eu_dst = true;

//+------------------------------------------------------------------+
//| time helpers (EU DST broker server clock <-> UTC <-> NY)         |
//+------------------------------------------------------------------+
datetime MakeDate(const int y, const int m, const int d, const int h=0, const int mi=0, const int s=0)
  {
   MqlDateTime dt;
   dt.year=y; dt.mon=m; dt.day=d; dt.hour=h; dt.min=mi; dt.sec=s;
   dt.day_of_week=0; dt.day_of_year=0;
   return StructToTime(dt);
  }

int DowOfDate(const int y, const int m, const int d)
  {
   MqlDateTime dt;
   TimeToStruct(MakeDate(y,m,d),dt);
   return dt.day_of_week;
  }

int DaysInMonth(const int y, const int m)
  {
   int ny=y, nm=m+1;
   if(nm>12){ nm=1; ny=y+1; }
   return (int)((MakeDate(ny,nm,1)-MakeDate(y,m,1))/86400);
  }

int NthWeekdayOfMonth(const int y, const int m, const int weekday, const int nth)
  {
   int firstDow=DowOfDate(y,m,1);
   int first=1+((weekday-firstDow+7)%7);
   return first+(nth-1)*7;
  }

int LastWeekdayOfMonth(const int y, const int m, const int weekday)
  {
   int dim=DaysInMonth(y,m);
   int lastDow=DowOfDate(y,m,dim);
   return dim-((lastDow-weekday+7)%7);
  }

datetime UsDstStartUtc(const int y)
  {
   return MakeDate(y,3,NthWeekdayOfMonth(y,3,0,2),7,0,0);
  }
datetime UsDstEndUtc(const int y)
  {
   return MakeDate(y,11,NthWeekdayOfMonth(y,11,0,1),6,0,0);
  }
bool IsUsDstUtc(const datetime utc)
  {
   MqlDateTime dt; TimeToStruct(utc,dt);
   return utc>=UsDstStartUtc(dt.year) && utc<UsDstEndUtc(dt.year);
  }
datetime EuDstStartUtc(const int y)
  {
   return MakeDate(y,3,LastWeekdayOfMonth(y,3,0),1,0,0);
  }
datetime EuDstEndUtc(const int y)
  {
   return MakeDate(y,10,LastWeekdayOfMonth(y,10,0),1,0,0);
  }
bool IsEuDstUtc(const datetime utc)
  {
   MqlDateTime dt; TimeToStruct(utc,dt);
   return utc>=EuDstStartUtc(dt.year) && utc<EuDstEndUtc(dt.year);
  }
datetime UtcToNy(const datetime utc)
  {
   return utc-(IsUsDstUtc(utc)?4*3600:5*3600);
  }
datetime ServerToUtc(const datetime srv)
  {
   datetime u=(datetime)((long)srv-g_srv_std_offset_sec);
   if(!g_srv_eu_dst) return u;
   for(int i=0;i<3;i++)
     {
      datetime un=(datetime)((long)srv-g_srv_std_offset_sec-(IsEuDstUtc(u)?3600:0));
      if(un==u) break;
      u=un;
     }
   return u;
  }
datetime UtcToServer(const datetime utc)
  {
   long off=g_srv_std_offset_sec+((g_srv_eu_dst && IsEuDstUtc(utc))?3600:0);
   return (datetime)((long)utc+off);
  }
datetime ServerToNy(const datetime srv) { return UtcToNy(ServerToUtc(srv)); }

string TimeStr(const datetime t)
  {
   return TimeToString(t,TIME_DATE|TIME_SECONDS);
  }

//+------------------------------------------------------------------+
//| small string helpers                                             |
//+------------------------------------------------------------------+
string UpperStr(const string s)
  {
   string o=s;
   StringToUpper(o);
   return o;
  }

string JsonStr(const string s)
  {
   string out="\"";
   int n=StringLen(s);
   for(int i=0;i<n;i++)
     {
      ushort c=StringGetCharacter(s,i);
      if(c=='\\') out+="\\\\";
      else if(c=='"') out+="\\\"";
      else if(c=='\r' || c=='\n') out+=" ";
      else if(c<32) out+=" ";
      else out+=ShortToString(c);
     }
   out+="\"";
   return out;
  }

string SanitizeCsv(const string s)
  {
   string out="";
   int n=StringLen(s);
   for(int i=0;i<n;i++)
     {
      ushort c=StringGetCharacter(s,i);
      if(c==',' || c=='"' || c=='\r' || c=='\n') c=' ';
      if(c<32 || c>126) c='?';
      out+=ShortToString(c);
     }
   StringTrimLeft(out); StringTrimRight(out);
   return out;
  }

string OutPath(const string name) { return InpOutSubdir+"\\"+name; }

bool WriteTextAtomic(const string filename, const string content)
  {
   string tmp=filename+".tmp";
   int h=FileOpen(tmp,FILE_WRITE|FILE_TXT|FILE_ANSI);
   if(h==INVALID_HANDLE) return false;
   FileWriteString(h,content);
   FileClose(h);
   FileDelete(filename);
   bool ok=FileMove(tmp,0,filename,FILE_REWRITE);
   if(!ok) ok=FileCopy(tmp,0,filename,FILE_REWRITE);
   FileDelete(tmp);
   return ok;
  }

//+------------------------------------------------------------------+
//| symbol map parsing / resolution                                  |
//+------------------------------------------------------------------+
void ParseSymbolMap()
  {
   g_nsym=0;
   string items[];
   int n=StringSplit(InpSymbolMap,';',items);
   for(int i=0;i<n && g_nsym<MAX_SYMS;i++)
     {
      string item=items[i];
      StringTrimLeft(item); StringTrimRight(item);
      if(item=="") continue;
      int colon=StringFind(item,":");
      if(colon<=0) continue;
      string logical=UpperStr(StringSubstr(item,0,colon));
      string cands=StringSubstr(item,colon+1);
      StringTrimLeft(logical); StringTrimRight(logical);
      string cand_arr[];
      int nc=StringSplit(cands,'|',cand_arr);
      string chosen="";
      for(int c=0;c<nc;c++)
        {
         string cand=cand_arr[c];
         StringTrimLeft(cand); StringTrimRight(cand);
         if(cand=="") continue;
         if(SymbolSelect(cand,true))
           {
            chosen=cand;
            break;
           }
        }
      g_logical[g_nsym]=logical;
      g_broker[g_nsym]=chosen;
      g_found[g_nsym]=(chosen!="");
      g_last_written[g_nsym]=0;
      g_ready[g_nsym]=false;
      g_seed_queued[g_nsym]=false;
      g_nsym++;
     }
  }

//+------------------------------------------------------------------+
//| file helpers                                                     |
//+------------------------------------------------------------------+
bool ReadLastBarTime(const string file, datetime &last_time)
  {
   last_time=0;
   if(!FileIsExist(file)) return false;
   int h=FileOpen(file,FILE_READ|FILE_BIN);
   if(h==INVALID_HANDLE) return false;
   ulong sz=FileSize(h);
   uint rec_size=(uint)sizeof(SrBar);
   if(sz<(ulong)rec_size || rec_size==0){ FileClose(h); return false; }
   long start=(long)(sz-rec_size);
   // align to record boundary
   long rem=start%(long)rec_size;
   if(rem!=0) start-=rem;
   if(start<0) start=0;
   FileSeek(h,(int)start,SEEK_SET);
   SrBar bar_arr[];
   uint n=(uint)FileReadArray(h,bar_arr,0,1);
   FileClose(h);
   if(n==0 || ArraySize(bar_arr)<1) return false;
   long tv=bar_arr[0].time;
   if(tv<=0) return false;
   last_time=(datetime)tv;
   return true;
  }

void EnqueueSeed(const int idx)
  {
   if(g_seed_queued[idx]) return;
   g_seed_queued[idx]=true;
   g_seed_queue[g_seed_qtail%MAX_SYMS]=idx;
   g_seed_qtail++;
  }

int PendingSeedCount()
  {
   int q=g_seed_qtail-g_seed_qhead;
   if(q<0) q=0;
   return q+(g_seed_active>=0?1:0);
  }

//+------------------------------------------------------------------+
//| spec / quotes / status writers                                   |
//+------------------------------------------------------------------+
string SymbolSpecJson(const int idx)
  {
   string logical=g_logical[idx];
   if(!g_found[idx])
      return JsonStr(logical)+":{\"logical\":"+JsonStr(logical)+",\"found\":false,\"broker_symbol\":"+JsonStr(g_broker[idx])+"}";
   string sym=g_broker[idx];
   MqlTick tick;
   bool has_tick=SymbolInfoTick(sym,tick);
   double bid=SymbolInfoDouble(sym,SYMBOL_BID);
   double ask=SymbolInfoDouble(sym,SYMBOL_ASK);
   double point=SymbolInfoDouble(sym,SYMBOL_POINT);
   double spread_price=(bid>0 && ask>=bid)?(ask-bid):0.0;
   double spread_points=(point>0)?spread_price/point:0.0;
   string s="{";
   s+="\"logical\":"+JsonStr(logical)+",";
   s+="\"found\":true,";
   s+="\"broker_symbol\":"+JsonStr(sym)+",";
   s+="\"description\":"+JsonStr(SymbolInfoString(sym,SYMBOL_DESCRIPTION))+",";
   s+="\"path\":"+JsonStr(SymbolInfoString(sym,SYMBOL_PATH))+",";
   s+="\"digits\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_DIGITS))+",";
   s+="\"point\":"+DoubleToString(point,10)+",";
   s+="\"tick_size\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_TRADE_TICK_SIZE),10)+",";
   s+="\"tick_value\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_TRADE_TICK_VALUE),10)+",";
   s+="\"tick_value_profit\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_TRADE_TICK_VALUE_PROFIT),10)+",";
   s+="\"tick_value_loss\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_TRADE_TICK_VALUE_LOSS),10)+",";
   s+="\"contract_size\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_TRADE_CONTRACT_SIZE),4)+",";
   s+="\"volume_min\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_VOLUME_MIN),4)+",";
   s+="\"volume_max\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_VOLUME_MAX),4)+",";
   s+="\"volume_step\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_VOLUME_STEP),4)+",";
   s+="\"stops_level\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_TRADE_STOPS_LEVEL))+",";
   s+="\"freeze_level\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_TRADE_FREEZE_LEVEL))+",";
   s+="\"spread_float\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_SPREAD_FLOAT))+",";
   s+="\"trade_mode\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_TRADE_MODE))+",";
   s+="\"calc_mode\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_TRADE_CALC_MODE))+",";
   s+="\"expiration_mode\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_EXPIRATION_MODE))+",";
   s+="\"filling_mode\":"+IntegerToString(SymbolInfoInteger(sym,SYMBOL_FILLING_MODE))+",";
   s+="\"swap_long\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_SWAP_LONG),6)+",";
   s+="\"swap_short\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_SWAP_SHORT),6)+",";
   s+="\"currency_base\":"+JsonStr(SymbolInfoString(sym,SYMBOL_CURRENCY_BASE))+",";
   s+="\"currency_profit\":"+JsonStr(SymbolInfoString(sym,SYMBOL_CURRENCY_PROFIT))+",";
   s+="\"currency_margin\":"+JsonStr(SymbolInfoString(sym,SYMBOL_CURRENCY_MARGIN))+",";
   s+="\"bid\":"+DoubleToString(bid,10)+",";
   s+="\"ask\":"+DoubleToString(ask,10)+",";
   s+="\"last\":"+DoubleToString(SymbolInfoDouble(sym,SYMBOL_LAST),10)+",";
   s+="\"spread_points\":"+DoubleToString(spread_points,4)+",";
   s+="\"spread_price\":"+DoubleToString(spread_price,10)+",";
   s+="\"tick_time\":"+IntegerToString(has_tick?(long)tick.time:0);
   s+="}";
   return JsonStr(logical)+":"+s;
  }

void WriteSymbolsFile()
  {
   string body="{\"updated_utc\":"+JsonStr(TimeStr(TimeGMT()))+
      ",\"updated_utc_epoch\":"+IntegerToString((long)TimeGMT())+
      ",\"updated_server\":"+JsonStr(TimeStr(TimeTradeServer()))+
      ",\"symbols\":{";
   for(int i=0;i<g_nsym;i++)
     {
      if(i>0) body+=",";
      body+=SymbolSpecJson(i);
     }
   body+="}}";
   if(!WriteTextAtomic(OutPath("symbols.json"),body))
      g_last_error="symbols.json write failed";
   g_last_spec_written=TimeTradeServer();
  }

void WriteQuotesFile()
  {
   datetime srv=TimeTradeServer();
   datetime gmt=TimeGMT();
   string body="{\"updated_utc\":"+JsonStr(TimeStr(gmt))+
      ",\"updated_utc_epoch\":"+IntegerToString((long)gmt)+
      ",\"updated_server\":"+JsonStr(TimeStr(srv))+
      ",\"updated_server_epoch\":"+IntegerToString((long)srv)+
      ",\"quotes\":{";
   for(int i=0;i<g_nsym;i++)
     {
      if(i>0) body+=",";
      string logical=g_logical[i];
      if(!g_found[i])
        {
         body+=JsonStr(logical)+":{\"bid\":0,\"ask\":0,\"last\":0,\"time\":0,\"spread_points\":0,\"spread_price\":0}";
         continue;
        }
      string sym=g_broker[i];
      MqlTick tick;
      bool ok=SymbolInfoTick(sym,tick);
      double bid=ok?tick.bid:0.0;
      double ask=ok?tick.ask:0.0;
      double last=ok?tick.last:0.0;
      double point=SymbolInfoDouble(sym,SYMBOL_POINT);
      double spread_price=(bid>0 && ask>=bid)?(ask-bid):0.0;
      double spread_points=(point>0)?spread_price/point:0.0;
      long t=ok?(long)tick.time:0;
      long tm=ok?(long)tick.time_msc:0;
      body+=JsonStr(logical)+":{";
      body+="\"bid\":"+DoubleToString(bid,10)+",";
      body+="\"ask\":"+DoubleToString(ask,10)+",";
      body+="\"last\":"+DoubleToString(last,10)+",";
      body+="\"time\":"+IntegerToString(t)+",";
      body+="\"time_msc\":"+IntegerToString(tm)+",";
      body+="\"volume\":"+IntegerToString(ok?tick.volume:0)+",";
      body+="\"spread_points\":"+DoubleToString(spread_points,4)+",";
      body+="\"spread_price\":"+DoubleToString(spread_price,10);
      body+="}";
     }
   body+="}}";
   if(!WriteTextAtomic(OutPath("quotes.json"),body))
      g_last_error="quotes.json write failed";
  }

void WriteStatusFile()
  {
   datetime gmt=TimeGMT();
   datetime srv=TimeTradeServer();
   string body="{";
   body+="\"ea_version\":\"1.00\",";
   body+="\"updated_utc\":"+JsonStr(TimeStr(gmt))+",";
   body+="\"updated_utc_epoch\":"+IntegerToString((long)gmt)+",";
   body+="\"server_time\":"+JsonStr(TimeStr(srv))+",";
   body+="\"server_epoch\":"+IntegerToString((long)srv)+",";
   body+="\"gmt_time\":"+JsonStr(TimeStr(gmt))+",";
   body+="\"server_minus_gmt_min\":"+IntegerToString((long)(srv-gmt)/60)+",";
   body+="\"connected\":"+((bool)TerminalInfoInteger(TERMINAL_CONNECTED)?"true":"false")+",";
   body+="\"terminal_build\":"+IntegerToString(TerminalInfoInteger(TERMINAL_BUILD))+",";
   body+="\"company\":"+JsonStr(AccountInfoString(ACCOUNT_COMPANY))+",";
   body+="\"server\":"+JsonStr(AccountInfoString(ACCOUNT_SERVER))+",";
   body+="\"account_login\":"+IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN))+",";
   body+="\"account_currency\":"+JsonStr(AccountInfoString(ACCOUNT_CURRENCY))+",";
   body+="\"leverage\":"+IntegerToString(AccountInfoInteger(ACCOUNT_LEVERAGE))+",";
   body+="\"timer_count\":"+IntegerToString((long)g_timer_count)+",";
   body+="\"last_error\":"+JsonStr(g_last_error)+",";
   body+="\"history_pending\":"+IntegerToString(PendingSeedCount())+",";
   body+="\"history_queue_len\":"+IntegerToString(g_seed_qtail-g_seed_qhead)+",";
   body+="\"history_current\":"+JsonStr(g_hist_current)+",";
   body+="\"history_done\":"+IntegerToString(g_hist_done)+",";
   body+="\"history_errors\":"+IntegerToString(g_hist_errors)+",";
   body+="\"history_error\":"+JsonStr(g_last_error)+",";
   body+="\"news_error\":"+JsonStr(g_news_error)+",";
   body+="\"news_updated_utc\":"+JsonStr(g_last_news_utc>0?TimeStr(g_last_news_utc):"")+",";
   body+="\"symbols_found\":"+IntegerToString(CountFound());
   body+="}";
   if(!WriteTextAtomic(OutPath("status.json"),body))
      g_last_error="status.json write failed";
  }

int CountFound()
  {
   int c=0;
   for(int i=0;i<g_nsym;i++) if(g_found[i]) c++;
   return c;
  }

//+------------------------------------------------------------------+
//| M1 history seeding and incremental appends                       |
//+------------------------------------------------------------------+
void LoadExistingBarCursors()
  {
   for(int i=0;i<g_nsym;i++)
     {
      g_last_written[i]=0;
      g_ready[i]=false;
      if(!g_found[i]) continue;
      string file=InpOutSubdir+"\\bars\\M1_"+g_logical[i]+".bin";
      datetime last=0;
      if(ReadLastBarTime(file,last) && last>0)
        {
         g_last_written[i]=last;
         g_ready[i]=true;
        }
     }
  }

void BuildSeedQueue()
  {
   if(!InpAutoHistory) return;
   for(int i=0;i<g_nsym;i++)
     {
      if(g_found[i] && !g_ready[i])
        {
         EnqueueSeed(i);
        }
     }
  }

void CloseSeedAbort(const bool remove_tmp)
  {
   if(g_hist_handle!=INVALID_HANDLE)
     {
      FileClose(g_hist_handle);
      g_hist_handle=INVALID_HANDLE;
     }
   if(remove_tmp && g_seed_tmp!="") FileDelete(g_seed_tmp);
   g_seed_active=-1;
   g_hist_current="";
   g_seed_retries=0;
  }

void StartNextSeed()
  {
   if(g_seed_active>=0) return;
   if(g_seed_qhead>=g_seed_qtail) return;
   int idx=g_seed_queue[g_seed_qhead%MAX_SYMS];
   g_seed_qhead++;
   if(idx<0 || idx>=g_nsym || !g_found[idx] || g_ready[idx]) return;
   g_seed_active=idx;
   g_seed_queued[idx]=false;
   g_hist_current=g_logical[idx];
   g_seed_final=InpOutSubdir+"\\bars\\M1_"+g_logical[idx]+".bin";
   g_seed_tmp=InpOutSubdir+"\\bars\\M1_"+g_logical[idx]+".seed.tmp";
   g_seed_from=StringToTime(InpHistoryFrom);
   if(g_seed_from<=0) g_seed_from=MakeDate(2024,1,1,0,0,0);
   g_seed_last_time=0;
   g_seed_retries=0;
   g_seed_next_retry=0;
   FileDelete(g_seed_tmp);
   g_hist_handle=FileOpen(g_seed_tmp,FILE_WRITE|FILE_BIN);
   if(g_hist_handle==INVALID_HANDLE)
     {
      g_last_error="cannot open seed tmp for "+g_logical[idx];
      g_hist_errors++;
      g_seed_active=-1;
      g_hist_current="";
      return;
     }
  }

void FinishSeedSuccess()
  {
   if(g_hist_handle!=INVALID_HANDLE)
     {
      FileFlush(g_hist_handle);
      FileClose(g_hist_handle);
      g_hist_handle=INVALID_HANDLE;
     }
   int idx=g_seed_active;
   if(g_seed_last_time>0)
     {
      FileDelete(g_seed_final);
      bool moved=FileMove(g_seed_tmp,0,g_seed_final,FILE_REWRITE);
      if(!moved) moved=FileCopy(g_seed_tmp,0,g_seed_final,FILE_REWRITE);
      FileDelete(g_seed_tmp);
      if(moved)
        {
         g_last_written[idx]=(datetime)g_seed_last_time;
         g_ready[idx]=true;
         g_hist_done++;
        }
      else
        {
         g_last_error="history rename failed for "+g_logical[idx];
         g_hist_errors++;
        }
     }
   else
     {
      FileDelete(g_seed_tmp);
      g_last_error="no bars seeded for "+g_logical[idx];
      g_hist_errors++;
     }
   g_seed_active=-1;
   g_hist_current="";
   g_seed_retries=0;
  }

void ProcessSeeding()
  {
   if(!InpAutoHistory) return;
   if(g_seed_active<0)
     {
      if(g_seed_qhead<g_seed_qtail) StartNextSeed();
      if(g_seed_active<0) return;
     }
   datetime now_srv=TimeTradeServer();
   if(now_srv<g_seed_next_retry) return;
   int idx=g_seed_active;
   string sym=g_broker[idx];
   datetime now_min=(datetime)(((long)now_srv/60)*60);
   if(g_seed_from<=0 || g_seed_from>=now_min)
     {
      FinishSeedSuccess();
      return;
     }
   MqlRates rates[];
   ResetLastError();
   int n=CopyRates(sym,PERIOD_M1,g_seed_from,now_min,rates);
   int err=GetLastError();
   if(n<0)
     {
      g_seed_retries++;
      if(g_seed_retries>InpHistoryMaxRetries)
        {
         g_last_error="seed failed "+g_logical[idx]+" err="+IntegerToString(err);
         g_hist_errors++;
         CloseSeedAbort(true);
         return;
        }
      g_seed_next_retry=(datetime)((long)now_srv+InpHistoryRetrySeconds);
      return;
     }
   int total=ArraySize(rates);
   long last_t=(long)g_seed_last_time;
   SrBar block[];
   ArrayResize(block,BAR_BLOCK);
   int bfill=0;
   int written=0;
   for(int i=0;i<total;i++)
     {
      datetime bt=rates[i].time;
      if(bt<g_seed_from) continue;
      if(bt>=now_min) continue;
      if((long)bt<=last_t) continue;
      block[bfill].time=(long)bt;
      block[bfill].open=rates[i].open;
      block[bfill].high=rates[i].high;
      block[bfill].low=rates[i].low;
      block[bfill].close=rates[i].close;
      block[bfill].volume=rates[i].tick_volume;
      block[bfill].spread=rates[i].spread;
      block[bfill].pad=0;
      bfill++;
      last_t=(long)bt;
      written++;
      if(bfill>=BAR_BLOCK)
        {
         FileWriteArray(g_hist_handle,block,0,bfill);
         bfill=0;
        }
     }
   if(bfill>0) FileWriteArray(g_hist_handle,block,0,bfill);
   FileFlush(g_hist_handle);
   g_seed_last_time=(datetime)last_t;
   g_seed_retries=0;
   FinishSeedSuccess();
  }

void AppendBarsForSymbol(const int idx)
  {
   if(!g_found[idx] || !g_ready[idx]) return;
   if(idx==g_seed_active) return;
   string sym=g_broker[idx];
   datetime now_srv=TimeTradeServer();
   datetime now_min=(datetime)(((long)now_srv/60)*60);
   long from=(long)g_last_written[idx]+1;
   if(from>=((long)now_min)) return;
   MqlRates rates[];
   ResetLastError();
   int n=CopyRates(sym,PERIOD_M1,(datetime)from,now_min,rates);
   if(n<=0) return;
   int total=ArraySize(rates);
   SrBar block[];
   ArrayResize(block,total);
   int cnt=0;
   long last_t=(long)g_last_written[idx];
   for(int i=0;i<total;i++)
     {
      datetime bt=rates[i].time;
      if((long)bt<=last_t) continue;
      if(bt>=now_min) continue;
      block[cnt].time=(long)bt;
      block[cnt].open=rates[i].open;
      block[cnt].high=rates[i].high;
      block[cnt].low=rates[i].low;
      block[cnt].close=rates[i].close;
      block[cnt].volume=rates[i].tick_volume;
      block[cnt].spread=rates[i].spread;
      block[cnt].pad=0;
      cnt++;
      last_t=(long)bt;
     }
   if(cnt<=0) return;
   string file=InpOutSubdir+"\\bars\\M1_"+g_logical[idx]+".bin";
   int h=FileOpen(file,FILE_READ|FILE_WRITE|FILE_BIN);
   if(h==INVALID_HANDLE)
     {
      g_last_error="append open failed "+g_logical[idx];
      return;
     }
   FileSeek(h,0,SEEK_END);
   FileWriteArray(h,block,0,cnt);
   FileClose(h);
   g_last_written[idx]=(datetime)last_t;
  }

void AppendAllReady()
  {
   for(int i=0;i<g_nsym;i++) AppendBarsForSymbol(i);
  }

//+------------------------------------------------------------------+
//| news classification (FOMC/NFP/CPI/PPI headline, NewsClass rules) |
//+------------------------------------------------------------------+
bool SrIsWordChar(const ushort c)
  {
   return (c>='A' && c<='Z') || (c>='0' && c<='9') || (c>='a' && c<='z');
  }
bool SrHasWord(const string upper, const string token)
  {
   int tlen=StringLen(token);
   if(tlen<=0) return false;
   int start=0;
   while(true)
     {
      int pos=StringFind(upper,token,start);
      if(pos<0) return false;
      bool leftOk=(pos==0) || !SrIsWordChar(StringGetCharacter(upper,pos-1));
      int after=pos+tlen;
      bool rightOk=(after>=StringLen(upper)) || !SrIsWordChar(StringGetCharacter(upper,after));
      if(leftOk && rightOk) return true;
      start=pos+tlen;
     }
   return false;
  }
bool SrCountryAllowed(const string cur, const string ctry)
  {
   if(cur=="" || ctry=="") return true;
   if(cur=="EUR") return ctry=="EU";
   if(cur=="USD") return ctry=="US";
   if(cur=="GBP") return ctry=="GB";
   if(cur=="JPY") return ctry=="JP";
   if(cur=="CHF") return ctry=="CH";
   if(cur=="CAD") return ctry=="CA";
   if(cur=="AUD") return ctry=="AU";
   if(cur=="NZD") return ctry=="NZ";
   return true;
  }
string NewsKindFromName(const string eventName, const string currency, const string country)
  {
   string u=UpperStr(eventName);
   string cur=UpperStr(currency);
   string ctry=UpperStr(country);
   if(!SrCountryAllowed(cur,ctry)) return "";
   bool isUsd=(cur=="" || cur=="USD");
   bool isFedName=(StringFind(u,"FOMC")>=0 || StringFind(u,"FEDERAL FUNDS RATE")>=0 ||
                   StringFind(u,"FED INTEREST RATE")>=0 || StringFind(u,"FEDERAL OPEN MARKET")>=0 ||
                   StringFind(u,"FED FUNDS RATE")>=0);
   if(isUsd && isFedName)
     {
      if(StringFind(u,"MINUTES")>=0) return "";
      if(StringFind(u,"PRESS CONFERENCE")>=0 || StringFind(u,"PRESSER")>=0) return "FOMC_PRESSER";
      if(StringFind(u,"SPEAKS")>=0 || StringFind(u,"SPEECH")>=0 ||
         StringFind(u,"TESTIMONY")>=0 || StringFind(u,"MEMBER")>=0) return "";
      if(StringFind(u,"STATEMENT")>=0 || StringFind(u,"INTEREST RATE DECISION")>=0 ||
         StringFind(u,"RATE DECISION")>=0 || StringFind(u,"FEDERAL FUNDS RATE")>=0 ||
         StringFind(u,"FED FUNDS RATE")>=0) return "FOMC_DECISION";
      return "";
     }
   if(StringFind(u,"FOMC PRESS CONFERENCE")>=0 || StringFind(u,"FOMC PRESSER")>=0) return "FOMC_PRESSER";
   if(StringFind(u,"ADP")>=0) return "";
   if(isUsd && StringFind(u,"PRIVATE")<0 &&
      (StringFind(u,"NON-FARM PAYROLLS")>=0 || StringFind(u,"NONFARM PAYROLLS")>=0 || SrHasWord(u,"NFP")))
      return "NFP";
   bool cpi=SrHasWord(u,"CPI") || SrHasWord(u,"HICP") ||
            StringFind(u,"CONSUMER PRICE INDEX")>=0 ||
            StringFind(u,"HARMONISED INDEX OF CONSUMER PRICES")>=0 ||
            StringFind(u,"HARMONIZED INDEX OF CONSUMER PRICES")>=0;
   if(cpi)
     {
      if(StringFind(u,"TOKYO")>=0) return "";
      if(StringFind(u,"CLEVELAND FED")>=0) return "";
      if(StringFind(u,"WEIGHTED MEDIAN")>=0) return "";
      if(StringFind(u,"TRIMMED MEAN")>=0) return "";
      return "CPI";
     }
   bool ppi=SrHasWord(u,"PPI") || SrHasWord(u,"IPPI") ||
            StringFind(u,"PRODUCER PRICE INDEX")>=0 ||
            StringFind(u,"CORPORATE GOODS PRICE INDEX")>=0 ||
            StringFind(u,"INDUSTRIAL PRODUCT PRICE")>=0;
   if(ppi) return "PPI";
   return "";
  }
bool NewsCurrencyListed(const string cur)
  {
   string list=",USD,EUR,GBP,CAD,JPY,CHF,NZD,AUD,";
   return StringFind(list,","+cur+",")>=0;
  }

void ExportNews()
  {
   datetime now_utc=TimeGMT();
   datetime from_utc=(datetime)((long)now_utc-InpNewsPastDays*SEC_DAY);
   datetime to_utc=(datetime)((long)now_utc+InpNewsFutureDays*SEC_DAY);
   datetime from_srv=UtcToServer(from_utc);
   datetime to_srv=UtcToServer(to_utc);
   string body="utc_time,ny_time,server_time,currency,country,importance,kind,event_name,event_id,headline_flag\n";
   int rows=0;
   long chunk_sec=30*SEC_DAY;
   for(long a=(long)from_srv;a<(long)to_srv;a+=chunk_sec)
     {
      datetime b=(datetime)MathMin((double)(a+chunk_sec),(double)to_srv);
      MqlCalendarValue vals[];
      ResetLastError();
      int n=CalendarValueHistory(vals,(datetime)a,b);
      if(n<0)
        {
         g_news_error="CalendarValueHistory failed err="+IntegerToString(GetLastError());
         continue;
        }
      for(int i=0;i<n;i++)
        {
         MqlCalendarEvent ev;
         if(!CalendarEventById(vals[i].event_id,ev)) continue;
         MqlCalendarCountry ctry;
         string cur="", code="";
         if(CalendarCountryById(ev.country_id,ctry))
           {
            cur=UpperStr(ctry.currency);
            code=UpperStr(ctry.code);
           }
         if(cur=="" || !NewsCurrencyListed(cur)) continue;
         int imp=(int)ev.importance;
         string kind=NewsKindFromName(ev.name,cur,code);
         if(imp<2 && kind=="") continue;
         datetime srv_t=vals[i].time;
         datetime utc_t=ServerToUtc(srv_t);
         datetime ny_t=UtcToNy(utc_t);
         string line=JsonStr(TimeStr(utc_t))+","+JsonStr(TimeStr(ny_t))+","+JsonStr(TimeStr(srv_t))+","+
            cur+","+code+","+IntegerToString(imp)+","+JsonStr(kind)+","+
            JsonStr(SanitizeCsv(ev.name))+","+IntegerToString(ev.id)+","+(kind!=""?"1":"0")+"\n";
         StringReplace(line,"\"","");
         body+=line;
         rows++;
        }
     }
   if(!WriteTextAtomic(OutPath("news.csv"),body))
     {
      if(g_news_error=="") g_news_error="news.csv write failed";
     }
   else
     {
      g_last_news_utc=now_utc;
      g_news_error="";
     }
  }

//+------------------------------------------------------------------+
//| EA lifecycle                                                     |
//+------------------------------------------------------------------+
int OnInit()
  {
   g_srv_std_offset_sec=(long)InpServerStdOffsetMin*60;
   g_srv_eu_dst=InpServerEuDst;
   if(!FolderCreate(InpOutSubdir))
     {
      // folder may already exist; keep going
     }
   FolderCreate(InpOutSubdir+"\\bars");
   ParseSymbolMap();
   LoadExistingBarCursors();
   if(InpAutoHistory) BuildSeedQueue();
   WriteSymbolsFile();
   WriteQuotesFile();
   WriteStatusFile();
   ExportNews();
   EventSetTimer(MathMax(1,InpTimerSeconds));
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   if(g_hist_handle!=INVALID_HANDLE)
     {
      FileClose(g_hist_handle);
      g_hist_handle=INVALID_HANDLE;
     }
   WriteQuotesFile();
   WriteStatusFile();
  }

void OnTimer()
  {
   g_timer_count++;
   WriteQuotesFile();
   datetime srv=TimeTradeServer();
   datetime now_utc=TimeGMT();
   if(g_last_spec_written<=0 || (long)srv-(long)g_last_spec_written>=InpSpecRefreshSeconds)
     {
      WriteSymbolsFile();
     }
   if(g_last_news_utc<=0 || (long)now_utc-(long)g_last_news_utc>=InpNewsRefreshMinutes*60)
     {
      ExportNews();
     }
   if(InpAutoHistory) ProcessSeeding();
   AppendAllReady();
   WriteStatusFile();
  }
