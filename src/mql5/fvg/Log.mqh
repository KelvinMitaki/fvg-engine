//+------------------------------------------------------------------+
//|  FVG Engine — append-only candidate/trade CSV log (RULES §11)    |
//+------------------------------------------------------------------+
#ifndef FVG_LOG_MQH
#define FVG_LOG_MQH

#include "Utils.mqh"
#include "NyTime.mqh"

#define FVG_RULE_VERSION "v0.3.2"

int g_logHandle = INVALID_HANDLE;

struct LogRecord
  {
   datetime tsServer;
   string   eventName;
   string   symbol;
   string   direction;
   string   session;
   string   htfTf;
   string   htfFormNy;
   string   htfTapNy;
   string   htfTop;
   string   htfBottom;
   string   opposingCount;
   string   htfLookback;
   string   dolPrice;
   string   dolLabel;
   string   dolDist;
   string   dolRoomR;
   string   dolMinRR;
   string   entryTf;
   string   mssTf;
   string   fvgTf;
   string   mssSwingNy;
   string   mssSwingPrice;
   string   mssConfirmNy;
   string   fvgFormNy;
   string   fvgTop;
   string   fvgBottom;
   string   fvgTouches;
   string   triggerNy;
   string   entryRef;
   string   sl;
   string   slDistPips;
   string   slPlanned;
   string   adr;
   string   adrN;
   string   slAdrMult;
   string   slTolPips;
   string   slDistOk;
   string   decision;
   string   reason;
   string   limitPrice;
   string   retraceCase;
   string   notes;
  };

void InitLogRecord(LogRecord &r)
  {
   r.tsServer = 0;
   r.eventName = "";
   r.symbol = "";
   r.direction = "";
   r.session = "";
   r.htfTf = "";
   r.htfFormNy = "";
   r.htfTapNy = "";
   r.htfTop = "";
   r.htfBottom = "";
   r.opposingCount = "";
   r.htfLookback = "";
   r.dolPrice = "";
   r.dolLabel = "";
   r.dolDist = "";
   r.dolRoomR = "";
   r.dolMinRR = "";
   r.entryTf = "";
   r.mssTf = "";
   r.fvgTf = "";
   r.mssSwingNy = "";
   r.mssSwingPrice = "";
   r.mssConfirmNy = "";
   r.fvgFormNy = "";
   r.fvgTop = "";
   r.fvgBottom = "";
   r.fvgTouches = "";
   r.triggerNy = "";
   r.entryRef = "";
   r.sl = "";
   r.slDistPips = "";
   r.slPlanned = "";
   r.adr = "";
   r.adrN = "";
   r.slAdrMult = "";
   r.slTolPips = "";
   r.slDistOk = "";
   r.decision = "";
   r.reason = "";
   r.limitPrice = "";
   r.retraceCase = "";
   r.notes = "";
  }

string NumStr(const double v, const int digits = 5)
  {
   if(v == EMPTY_VALUE || !MathIsValidNumber(v)) return "";
   return DoubleToString(v, digits);
  }

bool LogOpen(const string file)
  {
   g_logHandle = FileOpen(file, FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI);
   bool fresh = false;
   if(g_logHandle == INVALID_HANDLE)
     {
      g_logHandle = FileOpen(file, FILE_WRITE | FILE_TXT | FILE_ANSI);
      fresh = true;
     }
   if(g_logHandle == INVALID_HANDLE)
      return false;
   if(!fresh && FileSize(g_logHandle) == 0)
      fresh = true;
   if(fresh)
     {
      string hdr =
         "ts_ny,ts_utc,ts_server,event,symbol,direction,session,"
         "htf_tf,htf_form_ny,htf_tap_ny,htf_top,htf_bottom,opposing_count,htf_lookback,"
         "dol_price,dol_label,dol_dist,dol_room_r,dol_min_rr,"
         "entry_tf,mss_tf,fvg_tf,mss_swing_ny,mss_swing_price,mss_confirm_ny,"
         "fvg_form_ny,fvg_top,fvg_bottom,fvg_touches,trigger_ny,"
         "entry_ref,sl,sl_dist_pips,sl_planned,adr,adr_n,sl_adr_mult,sl_tol_pips,sl_dist_ok,"
         "decision,reason,limit_price,retrace_case,notes,rule_version\n";
      FileWriteString(g_logHandle, hdr);
     }
   else
      FileSeek(g_logHandle, 0, SEEK_END);
   return true;
  }

void LogClose()
  {
   if(g_logHandle != INVALID_HANDLE)
     {
      FileFlush(g_logHandle);
      FileClose(g_logHandle);
      g_logHandle = INVALID_HANDLE;
     }
  }

void LogWrite(LogRecord &r)
  {
   if(g_logHandle == INVALID_HANDLE) return;
   datetime utc = ServerToUtc(r.tsServer);
   datetime ny = UtcToNy(utc);
   string line = "";
   line += CsvField(NyTimeStr(ny)) + ",";
   line += CsvField(TimeToString(utc, TIME_DATE | TIME_SECONDS)) + ",";
   line += CsvField(TimeToString(r.tsServer, TIME_DATE | TIME_SECONDS)) + ",";
   line += CsvField(r.eventName) + ",";
   line += CsvField(r.symbol) + ",";
   line += CsvField(r.direction) + ",";
   line += CsvField(r.session) + ",";
   line += CsvField(r.htfTf) + ",";
   line += CsvField(r.htfFormNy) + ",";
   line += CsvField(r.htfTapNy) + ",";
   line += CsvField(r.htfTop) + ",";
   line += CsvField(r.htfBottom) + ",";
   line += CsvField(r.opposingCount) + ",";
   line += CsvField(r.htfLookback) + ",";
   line += CsvField(r.dolPrice) + ",";
   line += CsvField(r.dolLabel) + ",";
   line += CsvField(r.dolDist) + ",";
   line += CsvField(r.dolRoomR) + ",";
   line += CsvField(r.dolMinRR) + ",";
   line += CsvField(r.entryTf) + ",";
   line += CsvField(r.mssTf) + ",";
   line += CsvField(r.fvgTf) + ",";
   line += CsvField(r.mssSwingNy) + ",";
   line += CsvField(r.mssSwingPrice) + ",";
   line += CsvField(r.mssConfirmNy) + ",";
   line += CsvField(r.fvgFormNy) + ",";
   line += CsvField(r.fvgTop) + ",";
   line += CsvField(r.fvgBottom) + ",";
   line += CsvField(r.fvgTouches) + ",";
   line += CsvField(r.triggerNy) + ",";
   line += CsvField(r.entryRef) + ",";
   line += CsvField(r.sl) + ",";
   line += CsvField(r.slDistPips) + ",";
   line += CsvField(r.slPlanned) + ",";
   line += CsvField(r.adr) + ",";
   line += CsvField(r.adrN) + ",";
   line += CsvField(r.slAdrMult) + ",";
   line += CsvField(r.slTolPips) + ",";
   line += CsvField(r.slDistOk) + ",";
   line += CsvField(r.decision) + ",";
   line += CsvField(r.reason) + ",";
   line += CsvField(r.limitPrice) + ",";
   line += CsvField(r.retraceCase) + ",";
   line += CsvField(r.notes) + ",";
   line += CsvField(FVG_RULE_VERSION) + "\n";
   FileWriteString(g_logHandle, line);
   FileFlush(g_logHandle);
  }

#endif // FVG_LOG_MQH
