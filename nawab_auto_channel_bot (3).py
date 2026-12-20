import asyncio
import logging
import requests

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ================= CONFIGURATION =================

BOT_TOKEN = "PASTE_NEW_BOT_TOKEN_HERE"
API_KEY = "PASTE_FULL_NAWAB_API_KEY_HERE"

API_URL = "https://nawabsmm.com/api/v2"

ADMIN_ID = 7439860263
CHANNEL_ID = -1002324665576

VIEWS_SERVICE_ID = 288
REACTIONS_SERVICE_ID = 880

VIEWS_QUANTITY = 2000
REACTIONS_QUANTITY = 50

# ==================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

orders = {}
processed_posts = set()


def api_request(payload):
    """Send a request to the SMM panel API."""
    data = dict(payload)
    data["key"] = API_KEY

    response = requests.post(API_URL, data=data, timeout=30)
    response.raise_for_status()
    result = response.json()

    if isinstance(result, dict) and result.get("error"):
        raise RuntimeError(str(result["error"]))

    return result


async def send_admin(context, message):
    await context.bot.send_message(chat_id=ADMIN_ID, text=message)


async def place_order(service_id, post_link, quantity):
    payload = {
        "action": "add",
        "service": service_id,
        "link": post_link,
        "quantity": quantity,
    }
    return await asyncio.to_thread(api_request, payload)


async def get_order_status(order_id):
    payload = {
        "action": "status",
        "order": order_id,
    }
    return await asyncio.to_thread(api_request, payload)


async def handle_new_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    post = update.channel_post
    if post is None or post.chat_id != CHANNEL_ID:
        return

    if post.message_id in processed_posts:
        return

    processed_posts.add(post.message_id)

    if post.chat.username:
        post_link = f"https://t.me/{post.chat.username}/{post.message_id}"
    else:
        # For private channels, the bot must have access to the channel.
        internal_id = str(CHANNEL_ID).replace("-100", "", 1)
        post_link = f"https://t.me/c/{internal_id}/{post.message_id}"

    await send_admin(
        context,
        f"New channel post detected.\n"
        f"Post: {post_link}\n"
        f"Submitting views and reactions orders..."
    )

    try:
        views_result = await place_order(
            VIEWS_SERVICE_ID, post_link, VIEWS_QUANTITY
        )
        reactions_result = await place_order(
            REACTIONS_SERVICE_ID, post_link, REACTIONS_QUANTITY
        )

        if not isinstance(views_result, dict) or "order" not in views_result:
            raise RuntimeError(f"Views order was not accepted: {views_result}")

        if not isinstance(reactions_result, dict) or "order" not in reactions_result:
            raise RuntimeError(
                f"Reactions order was not accepted: {reactions_result}"
            )

        orders[post.message_id] = {
            "views_order_id": str(views_result["order"]),
            "reactions_order_id": str(reactions_result["order"]),
            "link": post_link,
            "notified": False,
        }

        await send_admin(
            context,
            f"Orders submitted.\n"
            f"Post: {post_link}\n"
            f"Views: 2,000 (Service {VIEWS_SERVICE_ID})\n"
            f"Views order ID: {views_result['order']}\n"
            f"Reactions: 50 (Service {REACTIONS_SERVICE_ID})\n"
            f"Reactions order ID: {reactions_result['order']}"
        )

    except Exception as exc:
        logger.exception("Order submission failed")
        await send_admin(
            context,
            f"Order submission failed.\n"
            f"Post: {post_link}\n"
            f"Error: {exc}"
        )


async def check_orders(context: ContextTypes.DEFAULT_TYPE):
    for post_id, order in list(orders.items()):
        if order["notified"]:
            continue

        try:
            views = await get_order_status(order["views_order_id"])
            reactions = await get_order_status(order["reactions_order_id"])

            views_status = str(views.get("status", "")).lower()
            reactions_status = str(reactions.get("status", "")).lower()

            if views_status in {"completed", "complete"} and reactions_status in {
                "completed", "complete"
            }:
                order["notified"] = True
                await send_admin(
                    context,
                    f"Both orders completed.\n"
                    f"Post: {order['link']}\n"
                    f"Views: Completed\n"
                    f"Reactions: Completed\n"
                    f"Post ID: {post_id}"
                )

        except Exception:
            logger.exception("Could not check order status for post %s", post_id)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        await update.effective_message.reply_text("Access denied.")
        return

    await update.effective_message.reply_text(
        "Auto Channel Order Bot is running.\n"
        f"Channel ID: {CHANNEL_ID}\n"
        f"Views: {VIEWS_QUANTITY}\n"
        f"Reactions: {REACTIONS_QUANTITY}"
    )


async def post_init(app: Application):
    app.job_queue.run_repeating(check_orders, interval=60, first=60)


def main():
    if BOT_TOKEN.startswith("PASTE_") or API_KEY.startswith("PASTE_"):
        raise ValueError(
            "Set BOT_TOKEN and API_KEY at the top of this file before running."
        )

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(filters.UpdateType.CHANNEL_POST, handle_new_post)
    )

    print("Bot starting...")
    app.run_polling(allowed_updates=["message", "channel_post"])


if __name__ == "__main__":
    main()
