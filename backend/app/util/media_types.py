"""Which files we accept, decided from their first bytes rather than what the sender claims.

Only plain media and PDFs: nothing a browser could run (no SVG, HTML, scripts or archives).
"""

# content type -> file extension used on disk
ALLOWED = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/heic": "heic",
    "application/pdf": "pdf",
    "video/mp4": "mp4",
    "video/3gpp": "3gp",
    "audio/ogg": "ogg",
}
IMAGES = {"image/jpeg", "image/png", "image/webp", "image/heic"}
# Shown in the browser (images, players); anything else is downloaded.
INLINE = IMAGES | {"video/mp4", "video/3gpp", "audio/ogg"}
# Images the vision model can read (it does not take HEIC).
VISION = {"image/jpeg", "image/png", "image/webp"}


def sniff(data: bytes) -> str | None:
    """The real type of the file from its magic bytes, or None if it is not one we accept."""
    head = data[:32]
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"OggS"):
        return "audio/ogg"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis"):
            return "image/heic"
        if brand.startswith(b"3gp") or brand.startswith(b"3g2"):
            return "video/3gpp"
        if brand in (b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash", b"iso4", b"iso5", b"iso6"):
            return "video/mp4"
    return None


def base_type(declared: str | None) -> str:
    """'image/jpeg; charset=x' -> 'image/jpeg'."""
    return (declared or "").split(";")[0].strip().lower()


def matches(declared: str | None, real: str) -> bool:
    """The sender's stated type agrees with the bytes. Missing or generic types are fine
    (email clients often send application/octet-stream); a different real type is not."""
    stated = base_type(declared)
    if stated in ("", "application/octet-stream", "binary/octet-stream"):
        return True
    aliases = {"image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg", "image/heif": "image/heic",
               "audio/opus": "audio/ogg", "video/3gpp2": "video/3gpp", "audio/ogg; codecs=opus": "audio/ogg"}
    return aliases.get(stated, stated) == real
