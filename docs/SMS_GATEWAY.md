# 2G SMS gateway: Android phone at the ER

When the ambulance has no data, the phone sends the handover as a <160-character SMS
(`GH1|M48|CHEST_PAIN_30M|BP76/50|...|#9CAB81`). An Android phone at the ER receives it, and a free
SMS-forwarder app posts it to the backend. The ER board updates on its own, with no copy and paste.

```
Ambulance phone ──SMS (no data)──▶ Android phone at ER ──internet──▶ /api/sms/webhook ──▶ ER board
```

Only SMS that contain a `GH1|…` packet become cases; OTPs, adverts and personal messages are ignored.
A secret token in the URL stops anyone else from posting fake patients.

---

## 1. Turn the webhook on (laptop, 2 min)

```bash
cd ~/Downloads/voiceai/backend
python3 -c "import secrets; print(secrets.token_urlsafe(16))"
```

Copy the printed value, then `open -e .env` and add a line:

```
SMS_WEBHOOK_TOKEN=<the value you copied>
```

Restart the backend. Check it from the laptop (use your tunnel link):

```bash
curl "https://<your-tunnel>.trycloudflare.com/api/sms/webhook?token=<token>"
```

Expected: `{"ok":true,"message":"GoldenHour SMS webhook is reachable"}`.
`401` = wrong token, `503` = token not set or backend not restarted.

## 2. Set up the Android phone (5 min)

Any app that forwards incoming SMS to a URL with an HTTP POST works. One free, open-source choice is
**"SMS to URL Forwarder"** (Google Play or F-Droid). In the app:

1. Allow it to **receive SMS** when Android asks, and allow notifications.
2. Add a forwarding rule:
   - **Sender**: `*` (any), or the ambulance phone's number to accept only that phone
   - **Webhook URL**: `https://<your-tunnel>.trycloudflare.com/api/sms/webhook?token=<token>`
   - **Method / format**: POST with JSON. The app's default template (with `"text": "%text%"`) is
     fine; the backend finds the packet in any field.
3. Turn off **battery optimisation** for the app (Settings → Apps → the app → Battery →
   Unrestricted), or Android may stop it in the background.
4. Keep this phone on **Wi-Fi or mobile data**, with the screen allowed to sleep.

The tunnel link changes every time you restart `cloudflared`. Update the URL in the app when it does.

## 3. Test it (3 min)

1. From any other phone, send this exact SMS to the Android phone:
   `GH1|M48|CHEST_PAIN_30M|BP90/60|HR118|SPO94|ESI1|ETA7M`
2. Within a few seconds the ER board shows a new ESI 1 card with the **VIA 2G SMS** badge.
3. Send an ordinary SMS ("hello"): nothing appears on the board. That is correct.

## 4. The real flow

Set `VITE_ER_SMS_NUMBER` in `frontend/.env.local` to the **Android phone's number** and restart the
frontend. Then on the ambulance phone: record a handover online, turn off Wi-Fi and mobile data, tap a
vital to correct it, tap **Open SMS App**, and send. The same case on the ER board updates; no
duplicate card is created, because the packet ends with the case ID.

## If it does not arrive

| Symptom | Fix |
| --- | --- |
| The app shows an HTTP error | Check the URL: tunnel link, `/api/sms/webhook`, `?token=` |
| 401 | Token in the app and in `backend/.env` differ |
| 503 | `SMS_WEBHOOK_TOKEN` not set, or backend not restarted |
| Nothing at all after a while | Battery optimisation stopped the app; set it to Unrestricted |
| Card appears twice | Cannot happen for the same SMS (retries are ignored for 10 minutes) |
| Gateway fails on stage | Use **Paste SMS** on the ER board: the same packet works there |
