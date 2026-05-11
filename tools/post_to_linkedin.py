"""
post_to_linkedin.py — Postet den taeglichen Content auf LinkedIn (mit optionalem Bild).

Liest .tmp/daily_posts.json und erstellt einen Post via LinkedIn API.
Falls .tmp/post_image.png existiert, wird das Bild hochgeladen und eingebettet.

Setup (einmalig):
    1. LinkedIn Developer App: https://www.linkedin.com/developers/apps/new
    2. Products > "Share on LinkedIn" beantragen
    3. Token holen: https://www.linkedin.com/developers/tools/oauth/token-generator
       Scopes: r_liteprofile, w_member_social
    4. In .env eintragen:
       LINKEDIN_ACCESS_TOKEN=dein_token
    Hinweis: Token laeuft nach 60 Tagen ab.

Usage:
    python tools/post_to_linkedin.py
    python tools/post_to_linkedin.py --dry-run
"""

import sys
import os
import json
import argparse
import requests
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))
from tools.utils import load_env, get_env, tmp_path


def get_person_urn(access_token: str) -> str:
    """Holt die Person URN automatisch via LinkedIn userinfo Endpoint."""
    headers = {"Authorization": f"Bearer {access_token}"}

    r = requests.get("https://api.linkedin.com/v2/userinfo", headers=headers)
    if r.status_code == 200:
        sub = r.json().get("sub")
        if sub:
            return f"urn:li:person:{sub}"

    r = requests.get("https://api.linkedin.com/v2/me", headers=headers)
    if r.status_code == 200:
        person_id = r.json().get("id")
        if person_id:
            return f"urn:li:person:{person_id}"

    raise RuntimeError(
        "Person URN konnte nicht automatisch geholt werden.\n"
        "Trage LINKEDIN_PERSON_URN manuell in .env ein (Format: urn:li:person:XXXXX)"
    )


def upload_image_to_linkedin(access_token: str, person_urn: str, image_path: Path) -> str | None:
    """Laedt ein Bild auf LinkedIn hoch und gibt die Asset-URN zurueck."""
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
    }

    # Schritt 1: Upload-URL registrieren
    register_payload = {
        "registerUploadRequest": {
            "recipes": ["urn:li:digitalmediaRecipe:feedshare-image"],
            "owner": person_urn,
            "serviceRelationships": [
                {
                    "relationshipType": "OWNER",
                    "identifier": "urn:li:userGeneratedContent",
                }
            ],
        }
    }

    r = requests.post(
        "https://api.linkedin.com/v2/assets?action=registerUpload",
        headers=headers,
        json=register_payload,
    )

    if r.status_code != 200:
        print(f"  WARNUNG: Bild-Upload fehlgeschlagen ({r.status_code}). Poste ohne Bild.")
        return None

    upload_data = r.json()
    upload_url = upload_data["value"]["uploadMechanism"]["com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest"]["uploadUrl"]
    asset_urn = upload_data["value"]["asset"]

    # Schritt 2: Bild-Bytes hochladen
    image_bytes = image_path.read_bytes()
    upload_headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "image/png",
    }
    upload_r = requests.put(upload_url, headers=upload_headers, data=image_bytes)

    if upload_r.status_code not in (200, 201):
        print(f"  WARNUNG: Bild-Upload fehlgeschlagen ({upload_r.status_code}). Poste ohne Bild.")
        return None

    print(f"  Bild hochgeladen: {asset_urn}")
    return asset_urn


def post_to_linkedin(access_token: str, person_urn: str, text: str, image_asset_urn: str | None, dry_run: bool) -> bool:
    if dry_run:
        bild_info = f"Mit Bild ({image_asset_urn})" if image_asset_urn else "Ohne Bild"
        print(f"[DRY RUN] LinkedIn Post ({len(text)} Zeichen) | {bild_info}:")
        print(text)
        return True

    url = "https://api.linkedin.com/v2/ugcPosts"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
    }

    if image_asset_urn:
        payload = {
            "author": person_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": text},
                    "shareMediaCategory": "IMAGE",
                    "media": [
                        {
                            "status": "READY",
                            "media": image_asset_urn,
                        }
                    ],
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            },
        }
    else:
        payload = {
            "author": person_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": text},
                    "shareMediaCategory": "NONE",
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            },
        }

    response = requests.post(url, headers=headers, json=payload)

    if response.status_code == 201:
        post_id = response.headers.get("X-RestLi-Id", "unbekannt")
        bild_status = "mit Bild" if image_asset_urn else "ohne Bild"
        print(f"OK LinkedIn Post veroeffentlicht {bild_status} (ID: {post_id})")
        return True
    else:
        print(f"FEHLER LinkedIn: {response.status_code} - {response.text}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Auf LinkedIn posten")
    parser.add_argument("--dry-run", action="store_true", help="Nur ausgeben, nicht posten")
    args = parser.parse_args()

    load_env()

    posts_file = tmp_path("daily_posts.json")
    if not posts_file.exists():
        print("FEHLER: .tmp/daily_posts.json nicht gefunden. Erst generate_content.py ausfuehren.")
        return 1

    data = json.loads(posts_file.read_text(encoding="utf-8"))
    text = data["posts"]["linkedin"]["text"]

    access_token = get_env("LINKEDIN_ACCESS_TOKEN")

    try:
        person_urn = os.getenv("LINKEDIN_PERSON_URN") or get_person_urn(access_token)
        print(f"Person URN: {person_urn}")
    except RuntimeError as e:
        print(str(e))
        return 1

    # Bild laden falls vorhanden und von heute
    image_path = tmp_path("post_image.png")
    image_asset_urn = None

    def image_is_fresh(path: Path) -> bool:
        from datetime import date
        mtime = datetime.fromtimestamp(path.stat().st_mtime).date()
        return mtime == date.today()

    if image_path.exists() and image_is_fresh(image_path) and not args.dry_run:
        print("Bild gefunden, lade hoch...")
        image_asset_urn = upload_image_to_linkedin(access_token, person_urn, image_path)
    elif image_path.exists() and not image_is_fresh(image_path):
        print("WARNUNG: Bild ist veraltet (nicht von heute) — poste ohne Bild.")
    elif image_path.exists() and args.dry_run:
        image_asset_urn = "urn:li:digitalmediaAsset:DRY_RUN_PREVIEW"

    success = post_to_linkedin(access_token, person_urn, text, image_asset_urn, args.dry_run)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
