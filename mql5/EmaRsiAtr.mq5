//+------------------------------------------------------------------+
//| EmaRsiAtr: EMA cross + RSI filter + ATR exits                    |
//| Rules: SPEC_STRATEGY.md. Research example, Strategy Tester only. |
//| Not financial advice, not for sale.                              |
//+------------------------------------------------------------------+
#property copyright "MIT License"
#property version   "1.00"
#property description "Research example for the Strategy Tester. It refuses to run on a live or demo chart."

input int    InpFastEma      = 20;     // Fast EMA period
input int    InpSlowEma      = 50;     // Slow EMA period
input int    InpRsiPeriod    = 14;     // RSI period
input double InpRsiLevel     = 50.0;   // RSI level
input int    InpAtrPeriod    = 14;     // ATR period (simple average)
input double InpStopAtr      = 1.5;    // Stop loss, x ATR
input double InpTargetAtr    = 3.0;    // Take profit, x ATR
input double InpLots         = 0.10;   // Lots
input long   InpMagic        = 20270101; // Magic number
input bool   InpExport       = false;  // Write bars, indicators and contract data to files
input bool   InpAllowHoldout = false;  // Allow dates from 2026-07-01 (final run only)

const datetime HOLDOUT_START = D'2026.07.01 00:00';

int      g_fast = INVALID_HANDLE;
int      g_slow = INVALID_HANDLE;
int      g_rsi  = INVALID_HANDLE;
int      g_atr  = INVALID_HANDLE;
datetime g_bar  = 0;              // open time of the bar that is forming now
bool     g_held = false;          // was a position open after the previous tick?
double   g_stop_distance   = 0;   // price distances for the position whose levels are not set yet
double   g_target_distance = 0;
int      g_level_retries   = 0;
int      g_entry_way       = 0;   // +1 or -1 while an entry for the forming bar is still to be filled
double   g_entry_atr       = 0;
int      g_delayed_entries = 0;   // entries the broker did not accept at the first tick
int      g_lost_entries    = 0;   // entries not accepted during the whole bar
int      g_first_spread    = -1;  // spread of the first tick of the forming bar, in points
int      g_file = INVALID_HANDLE;

//+------------------------------------------------------------------+
int OnInit()
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      Print("This EA runs in the Strategy Tester only.");
      return INIT_FAILED;
     }
   if(_Period != PERIOD_H1)
     {
      Print("Use the H1 timeframe.");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(InpFastEma < 1 || InpSlowEma <= InpFastEma || InpRsiPeriod < 2 || InpAtrPeriod < 1 ||
      InpStopAtr <= 0 || InpTargetAtr <= 0 || InpLots <= 0)
      return INIT_PARAMETERS_INCORRECT;

   g_fast = iMA(_Symbol, _Period, InpFastEma, 0, MODE_EMA, PRICE_CLOSE);
   g_slow = iMA(_Symbol, _Period, InpSlowEma, 0, MODE_EMA, PRICE_CLOSE);
   g_rsi  = iRSI(_Symbol, _Period, InpRsiPeriod, PRICE_CLOSE);
   g_atr  = iATR(_Symbol, _Period, InpAtrPeriod);
   if(g_fast == INVALID_HANDLE || g_slow == INVALID_HANDLE || g_rsi == INVALID_HANDLE || g_atr == INVALID_HANDLE)
      return INIT_FAILED;
   return INIT_SUCCEEDED;
  }

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   if(g_file != INVALID_HANDLE)
      FileClose(g_file);
  }

//+------------------------------------------------------------------+
//| Called once after the last tick of the test.                     |
//+------------------------------------------------------------------+
double OnTester()
  {
   if(g_file != INVALID_HANDLE)
      WriteBar(0);                // the last bar is complete: no tick of the period is left
   PrintFormat("EmaRsiAtr: level retries %d, delayed entries %d, lost entries %d",
               g_level_retries, g_delayed_entries, g_lost_entries);
   return 0;
  }

//+------------------------------------------------------------------+
void OnTick()
  {
   if(!InpAllowHoldout && TimeCurrent() >= HOLDOUT_START)
     {
      Print("Holdout reached without permission: test stopped.");
      TesterStop();
      return;
     }

   ulong ticket = FindPosition();
   if(ticket != 0 && g_stop_distance > 0)
      SetLevels(ticket);

   datetime now = iTime(_Symbol, _Period, 0);
   if(now != g_bar && now != 0)
     {
      bool first_bar = (g_bar == 0);
      if(InpExport)
         ExportNewBar(first_bar);
      g_bar = now;
      if(g_entry_way != 0)
         g_lost_entries++;
      g_entry_way = 0;
      // g_held, not ticket: a position that was open at the last close blocks the signal even if
      // the first tick of this bar has just closed it. The bar before the period gives no signal.
      if(!first_bar && !g_held && ticket == 0)
        {
         ReadSignal();
         if(g_entry_way != 0 && !Enter())
           {
            g_delayed_entries++;
            PrintFormat("Entry not accepted at the open, will be repeated during this bar");
           }
        }
     }
   else
      if(g_entry_way != 0)
         Enter();     // the trade session can open some minutes after the first quote
   g_held = (FindPosition() != 0);
  }

//+------------------------------------------------------------------+
void ReadSignal()
  {
   double fast[2], slow[2], rsi[1], atr[1];   // index 1 is the newest closed bar
   if(CopyBuffer(g_fast, 0, 1, 2, fast) != 2 || CopyBuffer(g_slow, 0, 1, 2, slow) != 2 ||
      CopyBuffer(g_rsi, 0, 1, 1, rsi) != 1 || CopyBuffer(g_atr, 0, 1, 1, atr) != 1)
     {
      PrintFormat("No indicator data, error %d", GetLastError());
      return;
     }
   bool buy  = fast[0] <= slow[0] && fast[1] > slow[1] && rsi[0] > InpRsiLevel;
   bool sell = fast[0] >= slow[0] && fast[1] < slow[1] && rsi[0] < InpRsiLevel;
   g_entry_way = buy ? 1 : sell ? -1 : 0;
   g_entry_atr = atr[0];
  }

//+------------------------------------------------------------------+
bool Enter()
  {
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick))
      return false;
   bool buy = g_entry_way > 0;
   MqlTradeRequest request = {};
   MqlTradeResult  result  = {};
   request.action       = TRADE_ACTION_DEAL;
   request.symbol       = _Symbol;
   request.magic        = InpMagic;
   request.volume       = InpLots;
   request.type         = buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   request.price        = buy ? tick.ask : tick.bid;
   request.type_filling = Filling();
   if(!OrderSend(request, result) || result.retcode != TRADE_RETCODE_DONE)
      return false;
   g_entry_way       = 0;
   g_stop_distance   = InpStopAtr * g_entry_atr;
   g_target_distance = InpTargetAtr * g_entry_atr;
   ulong ticket = FindPosition();
   if(ticket != 0)
      SetLevels(ticket);
   return true;
  }

//+------------------------------------------------------------------+
//| Stop and target from the real fill price, rounded to a tick.     |
//+------------------------------------------------------------------+
void SetLevels(const ulong ticket)
  {
   double open = PositionGetDouble(POSITION_PRICE_OPEN);
   int    way  = PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? 1 : -1;
   MqlTradeRequest request = {};
   MqlTradeResult  result  = {};
   request.action   = TRADE_ACTION_SLTP;
   request.symbol   = _Symbol;
   request.position = ticket;
   request.sl       = ToTick(open - way * g_stop_distance);
   request.tp       = ToTick(open + way * g_target_distance);
   if(OrderSend(request, result) && result.retcode == TRADE_RETCODE_DONE)
     {
      g_stop_distance   = 0;
      g_target_distance = 0;
      return;
     }
   g_level_retries++;
   if(g_level_retries <= 20)
      PrintFormat("Levels refused, retcode %u", result.retcode);
  }

//+------------------------------------------------------------------+
double ToTick(const double price)
  {
   double tick = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   return NormalizeDouble(MathRound(price / tick) * tick, _Digits);
  }

//+------------------------------------------------------------------+
//| Selects the EA's position and returns its ticket, 0 if none.     |
//+------------------------------------------------------------------+
ulong FindPosition()
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket != 0 && PositionGetString(POSITION_SYMBOL) == _Symbol && PositionGetInteger(POSITION_MAGIC) == InpMagic)
         return ticket;
     }
   return 0;
  }

//+------------------------------------------------------------------+
ENUM_ORDER_TYPE_FILLING Filling()
  {
   long modes = SymbolInfoInteger(_Symbol, SYMBOL_FILLING_MODE);
   if((modes & SYMBOL_FILLING_FOK) != 0)
      return ORDER_FILLING_FOK;
   if((modes & SYMBOL_FILLING_IOC) != 0)
      return ORDER_FILLING_IOC;
   return ORDER_FILLING_RETURN;
  }

//+------------------------------------------------------------------+
//| Export                                                           |
//+------------------------------------------------------------------+
void ExportNewBar(const bool first_bar)
  {
   if(first_bar)
     {
      g_file = FileOpen("EmaRsiAtr_bars.csv", FILE_WRITE | FILE_TXT | FILE_ANSI);
      if(g_file == INVALID_HANDLE)
        {
         PrintFormat("Cannot write the export, error %d", GetLastError());
         TesterStop();
         return;
        }
      FileWriteString(g_file, "server_time,open,high,low,close,tick_volume,spread,first_spread,ema_fast,ema_slow,rsi,atr\n");
      // All history the tester gives to the indicators: the first bar is their seed.
      for(int shift = Bars(_Symbol, _Period) - 1; shift >= 1; shift--)
         WriteBar(shift);
      WriteContract();
     }
   else
      WriteBar(1);
   MqlTick tick;
   g_first_spread = SymbolInfoTick(_Symbol, tick) ? (int)MathRound((tick.ask - tick.bid) / _Point) : -1;
  }

//+------------------------------------------------------------------+
void WriteBar(const int shift)
  {
   MqlRates rates[1];
   double fast[1], slow[1], rsi[1], atr[1];
   if(CopyRates(_Symbol, _Period, shift, 1, rates) != 1 ||
      CopyBuffer(g_fast, 0, shift, 1, fast) != 1 || CopyBuffer(g_slow, 0, shift, 1, slow) != 1 ||
      CopyBuffer(g_rsi, 0, shift, 1, rsi) != 1 || CopyBuffer(g_atr, 0, shift, 1, atr) != 1)
     {
      PrintFormat("Export: no data at shift %d, error %d", shift, GetLastError());
      return;
     }
   FileWriteString(g_file, StringFormat("%s,%s,%s,%s,%s,%I64d,%d,%d,%.17g,%.17g,%.17g,%.17g\n",
                   TimeToString(rates[0].time, TIME_DATE | TIME_MINUTES),
                   DoubleToString(rates[0].open, _Digits), DoubleToString(rates[0].high, _Digits),
                   DoubleToString(rates[0].low, _Digits), DoubleToString(rates[0].close, _Digits),
                   rates[0].tick_volume, rates[0].spread, g_first_spread,
                   fast[0], slow[0], rsi[0], atr[0]));
  }

//+------------------------------------------------------------------+
void WriteContract()
  {
   int file = FileOpen("EmaRsiAtr_contract.csv", FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(file == INVALID_HANDLE)
      return;
   FileWriteString(file, "key,value\n");
   FileWriteString(file, "symbol," + _Symbol + "\n");
   Put(file, "digits", _Digits);
   Put(file, "contract_size", SymbolInfoDouble(_Symbol, SYMBOL_TRADE_CONTRACT_SIZE));
   Put(file, "tick_size", SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE));
   Put(file, "tick_value", SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE));
   Put(file, "volume_min", SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN));
   Put(file, "volume_step", SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP));
   Put(file, "stops_level_points", (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL));
   Put(file, "freeze_level_points", (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_FREEZE_LEVEL));
   Put(file, "spread_floating", (double)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD_FLOAT));
   FileWriteString(file, "swap_mode," + EnumToString((ENUM_SYMBOL_SWAP_MODE)SymbolInfoInteger(_Symbol, SYMBOL_SWAP_MODE)) + "\n");
   Put(file, "swap_long", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_LONG));
   Put(file, "swap_short", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_SHORT));
   FileWriteString(file, "swap_triple_day," + EnumToString((ENUM_DAY_OF_WEEK)SymbolInfoInteger(_Symbol, SYMBOL_SWAP_ROLLOVER3DAYS)) + "\n");
   Put(file, "swap_sunday", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_SUNDAY));
   Put(file, "swap_monday", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_MONDAY));
   Put(file, "swap_tuesday", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_TUESDAY));
   Put(file, "swap_wednesday", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_WEDNESDAY));
   Put(file, "swap_thursday", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_THURSDAY));
   Put(file, "swap_friday", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_FRIDAY));
   Put(file, "swap_saturday", SymbolInfoDouble(_Symbol, SYMBOL_SWAP_SATURDAY));
   FileWriteString(file, "calc_mode," + EnumToString((ENUM_SYMBOL_CALC_MODE)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_CALC_MODE)) + "\n");
   FileWriteString(file, "execution_mode," + EnumToString((ENUM_SYMBOL_TRADE_EXECUTION)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_EXEMODE)) + "\n");
   Put(file, "filling_modes", (double)SymbolInfoInteger(_Symbol, SYMBOL_FILLING_MODE));
   Put(file, "leverage", (double)AccountInfoInteger(ACCOUNT_LEVERAGE));
   double margin = 0;
   MqlTick tick;
   if(SymbolInfoTick(_Symbol, tick) && OrderCalcMargin(ORDER_TYPE_BUY, _Symbol, InpLots, tick.ask, margin))
     {
      Put(file, "first_ask", tick.ask);
      Put(file, "margin_at_first_ask", margin);
     }
   string days[7] = {"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"};
   for(int day = 0; day < 7; day++)
     {
      datetime from, to;
      for(uint i = 0; SymbolInfoSessionQuote(_Symbol, (ENUM_DAY_OF_WEEK)day, i, from, to); i++)
         PutSession(file, "quote_session_" + days[day], from, to);
      for(uint i = 0; SymbolInfoSessionTrade(_Symbol, (ENUM_DAY_OF_WEEK)day, i, from, to); i++)
         PutSession(file, "trade_session_" + days[day], from, to);
     }
   Put(file, "terminal_build", (double)TerminalInfoInteger(TERMINAL_BUILD));
   FileClose(file);
  }

//+------------------------------------------------------------------+
void PutSession(const int file, const string key, const datetime from, const datetime to)
  {
   int a = (int)((long)from / 60), b = (int)((long)to / 60);
   FileWriteString(file, StringFormat("%s,%02d:%02d-%02d:%02d\n", key, a / 60, a % 60, b / 60, b % 60));
  }

//+------------------------------------------------------------------+
void Put(const int file, const string key, const double value)
  {
   FileWriteString(file, StringFormat("%s,%.10g\n", key, value));
  }
//+------------------------------------------------------------------+
