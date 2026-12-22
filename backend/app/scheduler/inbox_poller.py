import logging
import time

from app.config.settings import settings
from app.client.gmail_client import GmailClient
from app.service import assignment_service
from app.service.email_processing_service import handle_message
from app.service.thread_sync_service import sync_active_tickets
from app.service.ticket_service import expire_stale

SYNC_EVERY = 10  # polls; at 30 s that is every 5 minutes
ASSIGN_EVERY = 2  # polls; about once a minute

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("poller")


def poll_once() -> int:
    gmail = GmailClient()
    message_ids = gmail.list_new_message_ids()
    for message_id in message_ids:
        try:
            handle_message(gmail, message_id)
        except Exception:
            # One bad email must not stop the loop.
            logger.exception("Failed to process %s", message_id)
    return len(message_ids)


def main() -> None:
    logger.info("Polling every %s seconds", settings.poll_interval_seconds)
    polls = 0
    while True:
        try:
            count = poll_once()
            if count:
                logger.info("Handled %s new messages", count)
            if polls % SYNC_EVERY == 0:
                # Replies colleagues send straight from Gmail are not in the inbox: fetch them.
                synced = sync_active_tickets(GmailClient())
                if synced:
                    logger.info("Synced %s messages from Gmail threads", synced)
        except Exception:
            logger.exception("Poll failed")
        if polls % SYNC_EVERY == 0:
            try:
                # Answered tickets the customer left quiet close themselves (and get an SMS).
                # Separate from the Gmail work, so it runs even when Gmail is unreachable.
                expired = expire_stale()
                if expired:
                    logger.info("Auto-closed %s quiet tickets", expired)
            except Exception:
                logger.exception("Auto-close failed")
        if polls % ASSIGN_EVERY == 0:
            try:
                # Escalated tickets: assign, remind away colleagues, move tickets on.
                done = assignment_service.run_due()
                if any(done.values()):
                    logger.info("Assignment: %s", done)
            except Exception:
                logger.exception("Assignment run failed")
        polls += 1
        time.sleep(settings.poll_interval_seconds)


if __name__ == "__main__":
    main()