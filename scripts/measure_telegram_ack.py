"""How long both webhooks take from receiving a button press to starting the answer to Telegram.

Runs the real Flask routes against a throwaway SQLite file, or the database in ``MEASURE_DATABASE_URL`` (never
production). Telegram is replaced by a function that waits as long as a slow network would, so the numbers are
the application's own share. Usage: python scripts/measure_telegram_ack.py [presses] [parallel]
"""
import itertools
import logging
import os
import statistics
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

NETWORK_SECONDS = 0.08
ADMIN, CUSTOMER = 900111222, 555000111
os.environ.update({
    "DATABASE_URL": os.environ.get("MEASURE_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/ack.db",
    "TELEGRAM_BOT_TOKEN": "111:QA", "TELEGRAM_WEBHOOK_SECRET": "qa_admin_secret_0123456789", "ADMIN_TELEGRAM_IDS": str(ADMIN),
    "CUSTOMER_TELEGRAM_BOT_TOKEN": "222:QA", "CUSTOMER_TELEGRAM_WEBHOOK_SECRET": "qa_customer_secret_0123456789",
    "FEATURE_LUMI_PET": "1", "FEATURE_LUMI_POINTS": "1", "FEATURE_LUMI_BOTS": "1", "PUBLIC_BASE_URL": "https://example.com",
})
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(presses: int, parallel: int) -> int:
    import app as app_mod
    import models
    import services.http_pool as pool
    import services.telegram_admin_bot as admin_bot
    import services.telegram_customer_service as customer_bot

    logging.disable(logging.WARNING)
    models.Base.metadata.create_all(models.engine)
    started, answers = threading.local(), {"admin": [], "customer": []}
    totals = {"admin": [], "customer": []}

    def sent(bot, method):
        if method == "answerCallbackQuery" and started.at is not None:
            answers[bot].append((time.perf_counter() - started.at) * 1000)
            started.at = None
        time.sleep(NETWORK_SECONDS)

    class Answer:
        status_code, content, text = 200, b"{}", "{}"

        def json(self):
            return {"ok": True, "result": {"message_id": 1}}

    def post(url, **_):
        sent("customer", url.rsplit("/", 1)[1])
        return Answer()

    def admin_call(method, **_):
        sent("admin", method)
        return Answer().json()

    def customer_call(_token, method, _payload=None, **_):
        sent("customer", method)
        return True, 200, Answer().json(), ""

    pool.pooled_post = customer_bot.pooled_post = post
    admin_bot.tg_api_call = admin_call
    customer_bot._call_telegram_bot_method_with_retry = customer_call
    numbers = itertools.count(int(time.time() * 1000))
    screens = {"admin": ("m:home", "o:l:A:1", "lm:home", "sh:home"), "customer": ("shop:home", "acc:me", "ord:mine", "acc:link")}
    paths = {"admin": ("/api/telegram/webhook", "TELEGRAM_WEBHOOK_SECRET", ADMIN),
             "customer": ("/api/telegram/customer-webhook", "CUSTOMER_TELEGRAM_WEBHOOK_SECRET", CUSTOMER)}

    def press(index):
        bot = ("admin", "customer")[index % 2]
        path, secret, who = paths[bot]
        body = {"update_id": next(numbers), "callback_query": {
            "id": f"cb{index}", "from": {"id": who, "first_name": "QA"}, "data": screens[bot][index // 2 % 4],
            "message": {"message_id": 1, "chat": {"id": who, "type": "private"}}}}
        started.at = begin = time.perf_counter()
        response = app_mod.app.test_client().post(path, json=body, headers={
            "X-Telegram-Bot-Api-Secret-Token": os.environ[secret]})
        totals[bot].append((time.perf_counter() - begin) * 1000)
        assert response.status_code == 200 and started.at is None, (bot, body, response.get_data(as_text=True)[:200])

    for index in range(8):
        press(index)  # A warm server; the first request of a new one is reported apart.
    cold = {bot: values[0] for bot, values in answers.items()}
    for store in (*answers.values(), *totals.values()):
        store.clear()
    with ThreadPoolExecutor(parallel) as workers:
        list(workers.map(press, range(presses)))

    print(f"{models.engine.dialect.name}, {presses} presses, {parallel} at a time, Telegram answers in {NETWORK_SECONDS * 1000:.0f} ms")
    worst = 0.0
    for bot, values in answers.items():
        cut = statistics.quantiles(values, n=100)
        worst = max(worst, cut[94])
        print(f"{bot:9} received -> answer starts: p50 {cut[49]:.1f} ms, p95 {cut[94]:.1f} ms, max {max(values):.1f} ms, "
              f"first ever {cold[bot]:.0f} ms | whole request p95 {statistics.quantiles(totals[bot], n=100)[94]:.0f} ms")
    return 0 if worst < 200 else 1


if __name__ == "__main__":
    sys.exit(main(*(int(value) for value in (sys.argv[1:] + ["200", "8"][len(sys.argv) - 1:]))))
