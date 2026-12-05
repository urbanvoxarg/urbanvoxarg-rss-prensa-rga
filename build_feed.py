import os
import json
import html
from datetime import datetime, timezone
import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
BASE_SITE_URL = "https://urbanvoxarg.github.io/urbanvoxarg-rss-prensa-rga"
DOCS_DIR = "docs"
IMG_DIR = os.path.join(DOCS_DIR, "img")
FEED_PATH = os.path.join(DOCS_DIR, "feed.xml")
STATE_PATH = os.path.join(DOCS_DIR, "state.json")
MAX_ITEMS = 30

os.makedirs(IMG_DIR, exist_ok=True)


def load_state():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"offset": 0, "items": {}, "groups": {}}


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def download_telegram_photo(file_id, msg_id, idx):
    if not file_id or not BOT_TOKEN:
        return None
    filename = f"{msg_id}_{idx}.jpg"
    filepath = os.path.join(IMG_DIR, filename)
    public_url = f"{BASE_SITE_URL}/img/{filename}"

    if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
        return public_url

    try:
        info_url = f"https://api.telegram.org/bot{BOT_TOKEN}/getFile?file_id={file_id}"
        info = requests.get(info_url, timeout=20).json()
        if not info.get("ok"):
            return None
        file_path = info["result"]["file_path"]
        dl_url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}"
        resp = requests.get(dl_url, timeout=25)
        if resp.status_code == 200 and resp.content:
            with open(filepath, "wb") as f:
                f.write(resp.content)
            return public_url
    except Exception as e:
        print(f"Error descargando foto {file_id}: {e}")
    return None


def parse_text_structure(raw_text, entities):
    if not raw_text:
        return "", "", ""

    lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
    if not lines:
        return "", "", ""

    title = lines[0]
    subtitle = ""
    body_lines = lines[1:]

    # Si la segunda línea fue formateada en cursiva en Telegram, tomarla como bajada
    if body_lines and entities:
        for ent in entities:
            if ent.get("type") == "italic":
                italic_text = raw_text[ent["offset"]:ent["offset"] + ent["length"]].strip()
                if italic_text and body_lines[0].startswith(italic_text[:25]):
                    subtitle = body_lines[0]
                    body_lines = body_lines[1:]
                break

    body_html = "".join(f"<p>{html.escape(p)}</p>" for p in body_lines)
    return title, subtitle, body_html


def process_updates(state):
    if not BOT_TOKEN:
        raise RuntimeError("Falta configurar el secret TELEGRAM_BOT_TOKEN en GitHub.")

    offset = state.get("offset", 0)
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {
        "offset": offset,
        "timeout": 10,
        "allowed_updates": json.dumps(["channel_post", "edited_channel_post"])
    }

    resp = requests.get(url, params=params, timeout=25).json()
    if not resp.get("ok"):
        raise RuntimeError(f"Error en API de Telegram: {resp}")

    updates = resp.get("result", [])
    items_map = state.get("items", {})
    groups_map = state.get("groups", {})

    for upd in updates:
        state["offset"] = max(state["offset"], upd["update_id"] + 1)
        post = upd.get("channel_post") or upd.get("edited_channel_post")
        if not post:
            continue

        msg_id = str(post["message_id"])
        chat_id = str(post["chat"]["id"])
        media_group_id = post.get("media_group_id")

        # Si pertenece a un álbum de varias fotos, agrupar bajo el primer mensaje del álbum
        target_id = msg_id
        if media_group_id:
            if media_group_id in groups_map:
                target_id = groups_map[media_group_id]
            else:
                groups_map[media_group_id] = msg_id
                target_id = msg_id

        raw_text = post.get("text") or post.get("caption") or ""
        entities = post.get("entities") or post.get("caption_entities") or []
        title, subtitle, body_html = parse_text_structure(raw_text, entities)

        existing = items_map.get(target_id, {
            "id": target_id,
            "chat_id": chat_id,
            "pub_date": datetime.fromtimestamp(post.get("date", 0), tz=timezone.utc).isoformat(),
            "title": "",
            "subtitle": "",
            "body_html": "",
            "images": []
        })

        # Actualizar texto si el mensaje trae texto (permite editar en Telegram y reflejarlo)
        if title or body_html:
            existing["title"] = title
            existing["subtitle"] = subtitle
            existing["body_html"] = body_html

        # Descargar la foto de mayor resolución
        photos = post.get("photo", [])
        if photos:
            best_photo = photos[-1]["file_id"]
            img_idx = len(existing["images"])
            local_url = download_telegram_photo(best_photo, msg_id, img_idx)
            if local_url and local_url not in existing["images"]:
                existing["images"].append(local_url)

        items_map[target_id] = existing

    # Filtrar solo notas que tengan título o texto, ordenar de más nueva a más vieja y recortar
    valid_ids = [
        k for k, v in items_map.items()
        if v.get("title") or v.get("body_html")
    ]
    sorted_ids = sorted(valid_ids, key=lambda x: int(x) if x.isdigit() else 0, reverse=True)
    trimmed = {k: items_map[k] for k in sorted_ids[:MAX_ITEMS]}

    state["items"] = trimmed
    state["groups"] = dict(list(groups_map.items())[-50:])
    return [trimmed[k] for k in sorted_ids[:MAX_ITEMS]]


def generate_rss(items):
    rss_items = []
    for item in items:
        title = item.get("title") or "Noticia Río Grande"
        subtitle = item.get("subtitle", "")
        body_html = item.get("body_html", "")
        images = item.get("images", [])
        guid = f"isla365-tg-{item['id']}"
        link = f"{BASE_SITE_URL}/feed.xml#{guid}"

        try:
            dt = datetime.fromisoformat(item["pub_date"])
        except Exception:
            dt = datetime.now(timezone.utc)
        rfc_date = dt.strftime("%a, %d %b %Y %H:%M:%S +0000")

        full_html_parts = []
        if subtitle:
            full_html_parts.append(f"<p><em><strong>{html.escape(subtitle)}</strong></em></p>")
        if body_html:
            full_html_parts.append(body_html)
        for img in images:
            full_html_parts.append(f'<p><img src="{html.escape(img)}" alt="{html.escape(title)}" /></p>')

        content_encoded = "\n".join(full_html_parts)
        enclosure = f'<enclosure url="{html.escape(images[0])}" type="image/jpeg" />' if images else ""

        rss_items.append(f"""    <item>
      <title>{html.escape(title)}</title>
      <link>{html.escape(link)}</link>
      <guid isPermaLink="false">{html.escape(guid)}</guid>
      <pubDate>{rfc_date}</pubDate>
      <category>RIO GRANDE</category>
      <description><![CDATA[{subtitle or title}]]></description>
      <content:encoded><![CDATA[{content_encoded}]]></content:encoded>
      {enclosure}
    </item>""")

    now_rfc = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Isla 365 Noticias - Redacción Telegram</title>
    <link>{BASE_SITE_URL}/feed.xml</link>
    <description>Feed editorial para LocucionAR - Categoría RIO GRANDE</description>
    <language>es-AR</language>
    <lastBuildDate>{now_rfc}</lastBuildDate>
{chr(10).join(rss_items)}
  </channel>
</rss>
"""
    with open(FEED_PATH, "w", encoding="utf-8") as f:
        f.write(rss_xml)


def main():
    state = load_state()
    items = process_updates(state)
    generate_rss(items)
    save_state(state)
    print(f"Feed actualizado con {len(items)} noticias.")


if __name__ == "__main__":
    main()
