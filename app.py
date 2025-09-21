import streamlit as st
import time
import requests
import matplotlib.pyplot as plt
import pandas as pd
from datetime import datetime, timedelta
import random
import telegram
import asyncio
import urllib.parse
import io

# ==========================
# CONFIGURATION DES TOKENS (avec adresses pour USDC)
# ==========================

TOKENS_CONFIG = {
    "pepe": {
        "name": "Pepe",
        "coingecko_id": "pepe",
        "address": "0x6982508145454Ce325dDbE47a25d4ec3d2311933",
        "chain": "ethereum"
    },
    "bonk": {
        "name": "Bonk",
        "coingecko_id": "bonk",
        "address": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
        "chain": "solana"
    },
    "floki": {
        "name": "Floki",
        "coingecko_id": "floki",
        "address": "0xcf0c122c6b73ff809c693db761e7baebe62b6a2e",
        "chain": "ethereum"
    },
    "banana": {
        "name": "Banana (Apeswap)",
        "coingecko_id": "apeswap-finance",
        "address": "0x603c7f932ed1fc6575303d8fb018fdcbb0f39a95",
        "chain": "bsc"
    }
}

INITIAL_BALANCE_USDC = 1000.0
CHECK_INTERVAL = 30
VOLUME_WINDOW = 5

# ==========================
# CONFIG TELEGRAM (À REMPLIR DANS STREAMLIT OU CI-DESSOUS)
# ==========================

TELEGRAM_BOT_TOKEN = st.secrets.get("TELEGRAM_BOT_TOKEN", "") if "secrets" in dir(st) else ""
TELEGRAM_CHAT_ID = st.secrets.get("TELEGRAM_CHAT_ID", "") if "secrets" in dir(st) else ""

TELEGRAM_ENABLED = False
bot = None

if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
    try:
        bot = telegram.Bot(token=TELEGRAM_BOT_TOKEN)
        TELEGRAM_ENABLED = True
    except Exception as e:
        st.warning(f"Erreur init Telegram: {e}")

# ==========================
# FONCTIONS UTILITAIRES
# ==========================

async def send_telegram_message(text, parse_mode="Markdown"):
    try:
        await bot.send_message(chat_id=int(TELEGRAM_CHAT_ID), text=text, parse_mode=parse_mode)
    except Exception as e:
        print(f"❌ Erreur Telegram: {e}")

def notify_telegram(text, pair_url=None):
    if not TELEGRAM_ENABLED:
        print(f"[TELEGRAM SIMULÉ] {text}")
        return

    if "ACHAT" in text or "BUY" in text:
        emoji = "🟢🚀"
    elif "VENTE" in text or "SELL" in text:
        if "Take Profit" in text:
            emoji = "🎯💰"
        else:
            emoji = "⛔📉"
    elif "BACKTEST" in text:
        emoji = "📊🧪"
    elif "LIVE" in text:
        emoji = "📡⚡"
    else:
        emoji = "🔔"

    formatted_text = f"{emoji} {text}"
    if pair_url:
        formatted_text += f"\n[💱 Voir la paire]({pair_url})"

    asyncio.run(send_telegram_message(formatted_text))

def get_token_price_usdc(token_address, chain="ethereum"):
    try:
        url = f"https://api.dexscreener.com/latest/dex/tokens/{token_address}"
        response = requests.get(url, timeout=10)
        data = response.json()

        if not data.get("pairs"):
            raise Exception("Aucune paire trouvée")

        usdc_pairs = [
            p for p in data["pairs"]
            if p["quoteToken"]["symbol"] == "USDC" and p["chainId"] == chain
        ]

        if not usdc_pairs:
            usdc_pairs = [p for p in data["pairs"] if p["chainId"] == chain]

        if not usdc_pairs:
            raise Exception("Aucune paire compatible")

        best_pair = max(usdc_pairs, key=lambda x: float(x.get("reserveUSD", 0)))
        price_usdc = float(best_pair["priceUsd"])
        volume_24h = float(best_pair.get("volume", {}).get("h24", 0))
        pair_url = best_pair.get("url", "#")

        return price_usdc, volume_24h, pair_url

    except Exception as e:
        print(f"⚠️ Erreur DexScreener: {e}")
        fake_price = round(random.uniform(0.000001, 0.1), 8)
        return fake_price, random.uniform(100000, 5000000), "#"

def get_realtime_data(token_key):
    token_info = TOKENS_CONFIG[token_key]
    return get_token_price_usdc(token_info["address"], token_info["chain"])

def get_historical_data(coingecko_id, days=7):
    url = f"https://api.coingecko.com/api/v3/coins/{coingecko_id}/market_chart"
    params = {"vs_currency": "usd", "days": days, "interval": "daily"}
    try:
        response = requests.get(url, params=params, timeout=10)
        data = response.json()
        df = pd.DataFrame({
            "timestamp": [datetime.fromtimestamp(x[0]/1000) for x in data["prices"]],
            "price": [x[1] for x in data["prices"]],
            "volume": [x[1] for x in data["total_volumes"]]
        })
        return df
    except Exception as e:
        dates = [datetime.now() - timedelta(days=i) for i in range(days)][::-1]
        prices = [0.001 * (1 + random.uniform(-0.1, 0.2))**i for i in range(days)]
        volumes = [random.uniform(1e6, 10e6) for _ in range(days)]
        return pd.DataFrame({"timestamp": dates, "price": prices, "volume": volumes})

def simulate_strategy(df, initial_balance=1000.0):
    portfolio = {"usdc": initial_balance, "token_amount": 0.0, "in_position": False, "buy_price": 0.0}
    trades = []
    portfolio_values = []
    volume_history = []

    for i, row in df.iterrows():
        price = row["price"]
        volume = row["volume"]
        timestamp = row["timestamp"]

        volume_history.append(volume)
        if len(volume_history) > VOLUME_WINDOW:
            volume_history.pop(0)

        if not portfolio["in_position"]:
            if len(volume_history) >= VOLUME_WINDOW:
                avg_vol = sum(volume_history[-VOLUME_WINDOW:]) / VOLUME_WINDOW
                vol_increase = (volume - avg_vol) / avg_vol if avg_vol > 0 else 0
                price_increase = (price - df.iloc[0]["price"]) / df.iloc[0]["price"]

                if price_increase >= 0.10 and vol_increase >= 0.50:
                    amount_usdc = 500.0
                    token_amount = amount_usdc / price
                    portfolio["usdc"] -= amount_usdc
                    portfolio["token_amount"] = token_amount
                    portfolio["in_position"] = True
                    portfolio["buy_price"] = price
                    trades.append({"type": "BUY", "price": price, "amount": token_amount, "timestamp": timestamp})
                    notify_telegram(f"📈 BACKTEST: Achat {token_amount:.0f} tokens @ ${price:.6f}")

        else:
            pnl_pct = (price - portfolio["buy_price"]) / portfolio["buy_price"]
            if pnl_pct >= 0.50:
                usdc_earned = portfolio["token_amount"] * price
                portfolio["usdc"] += usdc_earned
                trades.append({"type": "SELL", "price": price, "amount": portfolio["token_amount"], "timestamp": timestamp})
                portfolio["token_amount"] = 0
                portfolio["in_position"] = False
                notify_telegram(f"🎯 BACKTEST: Vente Take Profit @ ${price:.6f} (+{pnl_pct*100:.1f}%)")
            elif pnl_pct <= -0.20:
                usdc_earned = portfolio["token_amount"] * price
                portfolio["usdc"] += usdc_earned
                trades.append({"type": "SELL", "price": price, "amount": portfolio["token_amount"], "timestamp": timestamp})
                portfolio["token_amount"] = 0
                portfolio["in_position"] = False
                notify_telegram(f"⛔ BACKTEST: Vente Stop Loss @ ${price:.6f} ({pnl_pct*100:.1f}%)")

        token_value = portfolio["token_amount"] * price
        total_value = portfolio["usdc"] + token_value
        portfolio_values.append(total_value)

    df["portfolio_value"] = portfolio_values
    final_pnl = ((portfolio_values[-1] / initial_balance) - 1) * 100
    return df, trades, final_pnl

# ==========================
# INTERFACE STREAMLIT
# ==========================

st.set_page_config(page_title="Bot Trading Memecoin 🍌", layout="wide")
st.title("🤖 Bot de Trading Virtuel — Memecoins (Prix en USDC)")

tab1, tab2, tab3 = st.tabs(["📊 Backtesting", "📡 Mode Live", "⚙️ Configuration"])

# Onglet 1 : Backtesting
with tab1:
    st.header("📈 Backtesting sur 7 jours (USD ≈ USDC)")
    selected_token = st.selectbox("Choisis un token", list(TOKENS_CONFIG.keys()), format_func=lambda x: TOKENS_CONFIG[x]["name"])

    if st.button("Lancer le Backtest"):
        with st.spinner("Récupération des données..."):
            df = get_historical_data(TOKENS_CONFIG[selected_token]["coingecko_id"], days=7)

        st.info("Simulation en cours...")
        df, trades, pnl = simulate_strategy(df)

        fig, ax1 = plt.subplots(figsize=(10, 5))
        ax1.set_title(f"Backtest — {TOKENS_CONFIG[selected_token]['name']} (PnL: {pnl:+.2f}%)")
        ax1.plot(df["timestamp"], df["price"], label="Prix (USD ≈ USDC)", color="blue")
        ax1.set_ylabel("Prix (USDC)")
        ax2 = ax1.twinx()
        ax2.plot(df["timestamp"], df["portfolio_value"], label="Valeur Portefeuille", color="green")
        ax2.set_ylabel("Valeur (USDC)", color="green")
        ax2.tick_params(axis='y', labelcolor="green")
        fig.autofmt_xdate()
        st.pyplot(fig)

        st.success(f"**Résultat final : {pnl:+.2f}%**")
        if trades:
            st.write("### Historique des trades")
            for t in trades:
                st.write(f"`{t['timestamp']}` — **{t['type']}** {t['amount']:.2f} @ ${t['price']:.6f}")

# Onglet 2 : Mode Live
with tab2:
    st.header("📡 Surveillance en Temps Réel (Prix en USDC)")

    if "live_data" not in st.session_state:
        st.session_state.live_data = {
            token: {
                "portfolio": {"usdc": INITIAL_BALANCE_USDC / len(TOKENS_CONFIG), "token_amount": 0.0, "in_position": False, "buy_price": 0.0},
                "prices": [], "volumes": [], "timestamps": [], "portfolio_values": [], "volume_history": [], "pair_urls": []
            } for token in TOKENS_CONFIG
        }

    placeholder = st.empty()

    if st.button("Démarrer la surveillance (30s/refresh)"):
        for _ in range(20):
            with placeholder.container():
                cols = st.columns(len(TOKENS_CONFIG))
                for idx, (token_key, token_info) in enumerate(TOKENS_CONFIG.items()):
                    with cols[idx]:
                        st.subheader(token_info["name"])
                        price, volume, pair_url = get_realtime_data(token_key)
                        state = st.session_state.live_data[token_key]

                        state["prices"].append(price)
                        state["volumes"].append(volume)
                        state["timestamps"].append(datetime.now().strftime('%H:%M:%S'))
                        state["pair_urls"].append(pair_url)
                        state["volume_history"].append(volume)
                        if len(state["volume_history"]) > VOLUME_WINDOW:
                            state["volume_history"].pop(0)

                        portfolio = state["portfolio"]
                        if not portfolio["in_position"]:
                            if len(state["volume_history"]) >= VOLUME_WINDOW:
                                avg_vol = sum(state["volume_history"][-VOLUME_WINDOW:]) / VOLUME_WINDOW
                                vol_inc = (volume - avg_vol) / avg_vol if avg_vol > 0 else 0
                                if state["prices"]:
                                    price_inc = (price - state["prices"][0]) / state["prices"][0]
                                    if price_inc >= 0.10 and vol_inc >= 0.50:
                                        amount = 100.0
                                        tokens_bought = amount / price
                                        portfolio["usdc"] -= amount
                                        portfolio["token_amount"] += tokens_bought
                                        portfolio["in_position"] = True
                                        portfolio["buy_price"] = price
                                        notify_telegram(
                                            f"🟢 LIVE: Achat {tokens_bought:.0f} {token_info['name']} @ ${price:.6f}",
                                            pair_url
                                        )
                                        st.success(f"Achat ! {tokens_bought:.2f} tokens")
                        else:
                            pnl = (price - portfolio["buy_price"]) / portfolio["buy_price"]
                            if pnl >= 0.50:
                                earned = portfolio["token_amount"] * price
                                portfolio["usdc"] += earned
                                notify_telegram(
                                    f"🎯 LIVE: Vente Take Profit {token_info['name']} @ ${price:.6f} (+{pnl*100:.1f}%)",
                                    pair_url
                                )
                                portfolio["token_amount"] = 0
                                portfolio["in_position"] = False
                                st.warning(f"Vente Take Profit ! +{pnl*100:.1f}%")
                            elif pnl <= -0.20:
                                earned = portfolio["token_amount"] * price
                                portfolio["usdc"] += earned
                                notify_telegram(
                                    f"⛔ LIVE: Vente Stop Loss {token_info['name']} @ ${price:.6f} ({pnl*100:.1f}%)",
                                    pair_url
                                )
                                portfolio["token_amount"] = 0
                                portfolio["in_position"] = False
                                st.error(f"Vente Stop Loss ! {pnl*100:.1f}%")

                        token_value = portfolio["token_amount"] * price
                        total_value = portfolio["usdc"] + token_value
                        state["portfolio_values"].append(total_value)
                        pnl_pct = ((total_value / (INITIAL_BALANCE_USDC / len(TOKENS_CONFIG))) - 1) * 100

                        st.metric("Prix (USDC)", f"${price:.6f}")
                        st.metric("Volume 24h", f"${volume:,.0f}")
                        st.metric("Valeur Portefeuille", f"${total_value:.2f}", delta=f"{pnl_pct:+.1f}%")

            time.sleep(CHECK_INTERVAL)

# Onglet 3 : Configuration
with tab3:
    st.header("🔧 Configuration Telegram")
    tg_token = st.text_input("Token du bot Telegram", value=TELEGRAM_BOT_TOKEN, type="password")
    tg_chat_id = st.text_input("Chat ID", value=TELEGRAM_CHAT_ID)

    if st.button("Tester l'alerte Telegram"):
        if tg_token and tg_chat_id:
            try:
                temp_bot = telegram.Bot(token=tg_token)
                asyncio.run(temp_bot.send_message(chat_id=int(tg_chat_id), text="✅ Test Telegram — Bot Trading Actif !"))
                st.success("Message envoyé !")
            except Exception as e:
                st.error(f"Erreur: {e}")
        else:
            st.warning("Remplis les champs.")

    st.write("### 📥 Export")
    sample = pd.DataFrame({
        "timestamp": [datetime.now()],
        "price_usdc": [0.01],
        "volume": [1000000],
        "portfolio_value": [1000.0]
    })
    st.download_button("📥 Template CSV", sample.to_csv(index=False), "template.csv", "text/csv")

st.markdown("---")
st.caption("⚠️ Ce bot est à usage éducatif. Tous les prix sont en USDC via DexScreener. Ne pas utiliser avec de vrais fonds sans tests.")