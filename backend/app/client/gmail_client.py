"""Gmail API client: the only module that talks to Gmail."""

import base64
from email.message import EmailMessage
from email.utils import parseaddr

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.config.settings import settings
from app.security.inbound_filter import cutoff_search_query, sender_search_query
from app.util.email_parsing import get_headers

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
PROCESSED_LABEL = "ai-processed"
ESCALATED_LABEL = "needs-human"


class GmailClient:
    def __init__(self) -> None:
        creds = Credentials(
            token=None,
            refresh_token=settings.google_refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            scopes=SCOPES,
        )
        self.service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        self.users = self.service.users()
        self.address = self.users.getProfile(userId="me").execute()["emailAddress"]
        self.label_ids = self._ensure_labels()

    def _ensure_labels(self) -> dict[str, str]:
        labels = self.users.labels().list(userId="me").execute().get("labels", [])
        ids = {label["name"]: label["id"] for label in labels}
        for name in (PROCESSED_LABEL, ESCALATED_LABEL):
            if name not in ids:
                label = self.users.labels().create(userId="me", body={"name": name}).execute()
                ids[name] = label["id"]
        return ids

    def list_new_message_ids(self, max_results: int = 10) -> list[str]:
        senders = sender_search_query(self.address)
        response = self.users.messages().list(
            userId="me",
            q=f"in:inbox -label:{PROCESSED_LABEL} {senders} {cutoff_search_query()}",
            maxResults=max_results,
        ).execute()
        return [message["id"] for message in response.get("messages", [])]

    def get_message(self, message_id: str) -> dict:
        return self.users.messages().get(userId="me", id=message_id, format="full").execute()

    def get_thread(self, thread_id: str) -> dict:
        return self.users.threads().get(userId="me", id=thread_id, format="full").execute()

    def get_attachment(self, message_id: str, attachment_id: str) -> bytes:
        """The bytes of one attachment (Gmail sends large files separately from the message)."""
        found = self.users.messages().attachments().get(
            userId="me", messageId=message_id, id=attachment_id).execute()
        return base64.urlsafe_b64decode(found["data"])

    def add_label(self, message_id: str, name: str) -> None:
        self.users.messages().modify(
            userId="me", id=message_id, body={"addLabelIds": [self.label_ids[name]]}
        ).execute()

    def add_thread_label(self, thread_id: str, name: str) -> None:
        self.users.threads().modify(
            userId="me", id=thread_id, body={"addLabelIds": [self.label_ids[name]]}
        ).execute()

    def remove_thread_label(self, thread_id: str, name: str) -> None:
        self.users.threads().modify(
            userId="me", id=thread_id, body={"removeLabelIds": [self.label_ids[name]]}
        ).execute()

    def latest_customer_message(self, thread: dict) -> dict | None:
        """The newest message in the thread that we did not send."""
        return latest_customer_message(thread, self.address)

    def is_escalated(self, thread: dict) -> bool:
        label_id = self.label_ids[ESCALATED_LABEL]
        return any(label_id in m.get("labelIds", []) for m in thread["messages"])

    def send_reply(self, message: dict, body: str, files: list[tuple[bytes, str, str]] | None = None) -> dict:
        """Reply in the thread. files: (bytes, content type, filename), already checked."""
        raw = base64.urlsafe_b64encode(build_reply(message, body, files).as_bytes()).decode()
        return self.users.messages().send(
            userId="me", body={"raw": raw, "threadId": message["threadId"]}
        ).execute()

    def send_email(self, to: str, subject: str, body: str) -> dict:
        """A new plain email from the support address, such as a reminder to a colleague."""
        raw = base64.urlsafe_b64encode(build_email(to, subject, body).as_bytes()).decode()
        return self.users.messages().send(userId="me", body={"raw": raw}).execute()


def build_email(to: str, subject: str, body: str) -> EmailMessage:
    email = EmailMessage()
    email["To"] = to
    email["Subject"] = subject.replace("\n", " ").replace("\r", " ")[:200]
    email.set_content(body)
    return email


def latest_customer_message(thread: dict, own_address: str) -> dict | None:
    """The newest message in a thread whose sender is not our own address."""
    for message in reversed(thread.get("messages", [])):
        sender = parseaddr(get_headers(message).get("from", ""))[1]
        if sender.lower() != own_address.lower():
            return message
    return None


def build_reply(message: dict, body: str, files: list[tuple[bytes, str, str]] | None = None) -> EmailMessage:
    """Compose the reply to a customer message."""
    headers = get_headers(message)
    subject = headers.get("subject", "")
    reply = EmailMessage()
    # Always the sender, never Reply-To: an email could set Reply-To to someone else's
    # address and make our support address send text to a third party.
    reply["To"] = headers["from"]
    reply["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    reply["In-Reply-To"] = headers["message-id"]
    reply["References"] = f"{headers.get('references', '')} {headers['message-id']}".strip()
    reply.set_content(body)
    for data, content_type, filename in files or []:
        maintype, subtype = content_type.split("/", 1)
        reply.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return reply
