#!/usr/bin/env python3
"""
Q1 2026 Stock Returns Ranking
Calculates top 30 gainers for:
- Taiwan Listed Stocks (TWSE)
- Taiwan OTC Stocks (TPEX)
- US S&P 500 Stocks (yfinance)
Period: 2026-01-02 ~ 2026-03-31
"""

import time
import logging
import requests
import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

Q1_START = "2026-01-02"
Q1_END = "2026-03-31"
TOP_N = 30
SLEEP_SEC = 0.5


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def retry_get(url: str, params: dict | None = None, retries: int = 3, timeout: int = 15) -> requests.Response:
    """GET with simple retry."""
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, params=params, timeout=timeout)
            resp.raise_for_status()
            return resp
        except Exception as exc:
            log.warning("Attempt %d/%d failed for %s: %s", attempt, retries, url, exc)
            if attempt < retries:
                time.sleep(SLEEP_SEC * attempt)
    raise RuntimeError(f"All {retries} attempts failed for {url}")


# ---------------------------------------------------------------------------
# TWSE – Taiwan Listed Stocks
# ---------------------------------------------------------------------------

TWSE_URL = "https://opendata.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"


def _twse_fetch_day(date_str: str) -> pd.DataFrame:
    """Fetch TWSE closing prices for a given date (YYYYMMDD)."""
    date_nodash = date_str.replace("-", "")
    log.info("TWSE: fetching %s", date_nodash)
    resp = retry_get(TWSE_URL, params={"response": "json", "date": date_nodash})
    data = resp.json()
    if not data:
        return pd.DataFrame()
    df = pd.DataFrame(data)
    return df


def _twse_find_trading_day(date_str: str, direction: int = -1, max_days: int = 7) -> pd.DataFrame:
    """Walk backward (direction=-1) or forward until we get data."""
    from datetime import datetime, timedelta
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    for _ in range(max_days):
        df = _twse_fetch_day(dt.strftime("%Y-%m-%d"))
        if not df.empty:
            return df
        dt += timedelta(days=direction)
        time.sleep(SLEEP_SEC)
    return pd.DataFrame()


def get_twse_returns() -> pd.DataFrame:
    """Return DataFrame with columns: stock_id, name, q1_return_pct."""
    log.info("=== TWSE: fetching Q1 start price ===")
    df_start = _twse_find_trading_day(Q1_START, direction=1)
    time.sleep(SLEEP_SEC)

    log.info("=== TWSE: fetching Q1 end price ===")
    df_end = _twse_find_trading_day(Q1_END, direction=-1)

    if df_start.empty or df_end.empty:
        log.error("TWSE: failed to fetch price data.")
        return pd.DataFrame()

    # Normalise columns – the API returns Chinese column names
    # Typical columns: Code, Name, ClosingPrice, ...
    col_map_start = {c: c for c in df_start.columns}
    col_map_end   = {c: c for c in df_end.columns}

    # Try to identify code / name / close columns robustly
    def find_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
        for c in candidates:
            if c in df.columns:
                return c
        return None

    code_col  = find_col(df_start, ["Code", "股票代號", "證券代號"])
    name_col  = find_col(df_start, ["Name", "股票名稱", "證券名稱"])
    close_col = find_col(df_start, ["ClosingPrice", "收盤價"])

    if not all([code_col, name_col, close_col]):
        log.error("TWSE: unexpected columns: %s", df_start.columns.tolist())
        return pd.DataFrame()

    df_start = df_start[[code_col, name_col, close_col]].rename(
        columns={code_col: "stock_id", name_col: "name", close_col: "close_start"}
    )
    df_end_col = find_col(df_end, ["ClosingPrice", "收盤價"])
    code_col_end = find_col(df_end, ["Code", "股票代號", "證券代號"])
    df_end = df_end[[code_col_end, df_end_col]].rename(
        columns={code_col_end: "stock_id", df_end_col: "close_end"}
    )

    df = df_start.merge(df_end, on="stock_id", how="inner")

    def to_float(x):
        try:
            return float(str(x).replace(",", ""))
        except Exception:
            return None

    df["close_start"] = df["close_start"].apply(to_float)
    df["close_end"]   = df["close_end"].apply(to_float)
    df = df.dropna(subset=["close_start", "close_end"])
    df = df[df["close_start"] > 0]
    df["q1_return_pct"] = (df["close_end"] - df["close_start"]) / df["close_start"] * 100
    df["q1_return_pct"] = df["q1_return_pct"].round(2)

    return df[["stock_id", "name", "q1_return_pct"]].sort_values("q1_return_pct", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# TPEX – Taiwan OTC Stocks
# ---------------------------------------------------------------------------

TPEX_URL = "https://www.tpex.org.tw/openapi/v1/tpex_stk_closingprice"


def _tpex_fetch_day(date_str: str) -> pd.DataFrame:
    """Fetch TPEX closing prices for a given date (YYYY-MM-DD)."""
    log.info("TPEX: fetching %s", date_str)
    resp = retry_get(TPEX_URL, params={"date": date_str})
    data = resp.json()
    if not data:
        return pd.DataFrame()
    return pd.DataFrame(data)


def _tpex_find_trading_day(date_str: str, direction: int = -1, max_days: int = 7) -> pd.DataFrame:
    from datetime import datetime, timedelta
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    for _ in range(max_days):
        df = _tpex_fetch_day(dt.strftime("%Y-%m-%d"))
        if not df.empty:
            return df
        dt += timedelta(days=direction)
        time.sleep(SLEEP_SEC)
    return pd.DataFrame()


def get_tpex_returns() -> pd.DataFrame:
    """Return DataFrame with columns: stock_id, name, q1_return_pct."""
    log.info("=== TPEX: fetching Q1 start price ===")
    df_start = _tpex_find_trading_day(Q1_START, direction=1)
    time.sleep(SLEEP_SEC)

    log.info("=== TPEX: fetching Q1 end price ===")
    df_end = _tpex_find_trading_day(Q1_END, direction=-1)

    if df_start.empty or df_end.empty:
        log.error("TPEX: failed to fetch price data.")
        return pd.DataFrame()

    def find_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
        for c in candidates:
            if c in df.columns:
                return c
        return None

    code_col  = find_col(df_start, ["SecuritiesCompanyCode", "Code", "股票代號"])
    name_col  = find_col(df_start, ["CompanyName",           "Name", "股票名稱"])
    close_col = find_col(df_start, ["Close", "ClosingPrice",          "收盤價"])

    if not all([code_col, name_col, close_col]):
        log.error("TPEX: unexpected columns: %s", df_start.columns.tolist())
        return pd.DataFrame()

    df_start = df_start[[code_col, name_col, close_col]].rename(
        columns={code_col: "stock_id", name_col: "name", close_col: "close_start"}
    )
    code_col_end  = find_col(df_end, ["SecuritiesCompanyCode", "Code", "股票代號"])
    close_col_end = find_col(df_end, ["Close", "ClosingPrice",          "收盤價"])
    df_end = df_end[[code_col_end, close_col_end]].rename(
        columns={code_col_end: "stock_id", close_col_end: "close_end"}
    )

    df = df_start.merge(df_end, on="stock_id", how="inner")

    def to_float(x):
        try:
            return float(str(x).replace(",", ""))
        except Exception:
            return None

    df["close_start"] = df["close_start"].apply(to_float)
    df["close_end"]   = df["close_end"].apply(to_float)
    df = df.dropna(subset=["close_start", "close_end"])
    df = df[df["close_start"] > 0]
    df["q1_return_pct"] = (df["close_end"] - df["close_start"]) / df["close_start"] * 100
    df["q1_return_pct"] = df["q1_return_pct"].round(2)

    return df[["stock_id", "name", "q1_return_pct"]].sort_values("q1_return_pct", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# S&P 500 – US Stocks via yfinance
# ---------------------------------------------------------------------------

SP500_WIKI = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


def get_sp500_tickers() -> list[tuple[str, str]]:
    """Scrape ticker + company name from Wikipedia."""
    log.info("S&P 500: fetching constituent list from Wikipedia")
    tables = pd.read_html(SP500_WIKI, header=0)
    df = tables[0]

    ticker_col  = "Symbol"
    name_col    = "Security"
    tickers = df[[ticker_col, name_col]].copy()
    tickers[ticker_col] = tickers[ticker_col].str.replace(".", "-", regex=False)  # BRK.B -> BRK-B
    return list(zip(tickers[ticker_col], tickers[name_col]))


def get_sp500_returns() -> pd.DataFrame:
    """Return DataFrame with columns: ticker, name, q1_return_pct."""
    try:
        import yfinance as yf
    except ImportError:
        log.error("yfinance not installed. Run: pip install yfinance")
        return pd.DataFrame()

    ticker_name_pairs = get_sp500_tickers()
    tickers = [t for t, _ in ticker_name_pairs]
    name_map = {t: n for t, n in ticker_name_pairs}

    log.info("S&P 500: downloading price data for %d tickers", len(tickers))

    # yfinance end date is exclusive, so add one day
    try:
        raw = yf.download(
            tickers,
            start=Q1_START,
            end="2026-04-01",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
    except Exception as exc:
        log.error("yfinance download failed: %s", exc)
        return pd.DataFrame()

    if raw.empty:
        log.error("yfinance returned empty data.")
        return pd.DataFrame()

    # Extract Close prices
    if isinstance(raw.columns, pd.MultiIndex):
        close = raw["Close"]
    else:
        close = raw[["Close"]]

    records = []
    for ticker in tickers:
        try:
            if ticker not in close.columns:
                log.warning("S&P 500: %s not in downloaded data, skipping", ticker)
                continue
            series = close[ticker].dropna()
            if len(series) < 2:
                log.warning("S&P 500: %s has insufficient data, skipping", ticker)
                continue
            price_start = series.iloc[0]
            price_end   = series.iloc[-1]
            ret = (price_end - price_start) / price_start * 100
            records.append({"ticker": ticker, "name": name_map.get(ticker, ""), "q1_return_pct": round(ret, 2)})
        except Exception as exc:
            log.warning("S&P 500: error processing %s: %s", ticker, exc)

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records).sort_values("q1_return_pct", ascending=False).reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# Display & Save
# ---------------------------------------------------------------------------

def display_and_save(df: pd.DataFrame, market: str, cols: list[str], csv_path: str) -> None:
    if df.empty:
        log.warning("%s: no data to display.", market)
        return

    top = df.head(TOP_N).copy()
    top.insert(0, "rank", range(1, len(top) + 1))
    top = top[["rank"] + cols + ["q1_return_pct"]]

    print(f"\n{'='*60}")
    print(f"  {market} Q1 2026 漲幅前 {TOP_N} 名")
    print(f"{'='*60}")
    print(top.to_string(index=False))

    top.to_csv(csv_path, index=False, encoding="utf-8-sig")
    log.info("Saved to %s", csv_path)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("\n*** Q1 2026 Stock Returns Ranking ***")
    print(f"Period: {Q1_START} ~ {Q1_END}\n")

    # --- TWSE ---
    try:
        twse_df = get_twse_returns()
        display_and_save(twse_df, "台股上市 (TWSE)", ["stock_id", "name"], "twse_q1_2026.csv")
    except Exception as exc:
        log.error("TWSE failed: %s", exc)

    time.sleep(SLEEP_SEC)

    # --- TPEX ---
    try:
        tpex_df = get_tpex_returns()
        display_and_save(tpex_df, "台股上櫃 (TPEX)", ["stock_id", "name"], "tpex_q1_2026.csv")
    except Exception as exc:
        log.error("TPEX failed: %s", exc)

    time.sleep(SLEEP_SEC)

    # --- S&P 500 ---
    try:
        sp500_df = get_sp500_returns()
        display_and_save(sp500_df, "美股 S&P 500", ["ticker", "name"], "sp500_q1_2026.csv")
    except Exception as exc:
        log.error("S&P 500 failed: %s", exc)

    print("\nDone. CSV files saved in current directory.\n")


if __name__ == "__main__":
    main()
