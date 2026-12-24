# Open the board on your phone

[中文](phone.zh-CN.md) · [README](../README.md)

The board listens on its own computer only (`127.0.0.1`). A phone reaches it through a tunnel that you open, and the board asks for a password. Until both are set, no phone can open it.

## 1. Open a tunnel

### Tailscale (recommended)

Only devices signed in to your own Tailscale account can get in. Nothing is put on the public internet.

1. Install [Tailscale](https://tailscale.com/download) on the computer and the phone, and sign in to the same account.
2. On the computer, run this (8780 is the board's port; use yours if you changed it):

   ```sh
   tailscale serve --bg 8780
   ```

   The first run prints a link where you agree to turn on HTTPS.
3. The command prints an address like `https://my-pc.something.ts.net`. That is the address to open on the phone.

`tailscale serve status` shows it, and `tailscale serve --https=443 off` turns it off. `tailscale funnel` would put the board on the public internet; it is not needed here.

### Cloudflare Tunnel (alternative)

For a phone where you would rather not install anything:

```sh
cloudflared tunnel --url http://127.0.0.1:8780
```

It prints a temporary address that changes with every run, which is fine for a try. For lasting use, follow [Cloudflare's guide](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/) to make a fixed tunnel on your own domain and put a Cloudflare Access login in front of it. Anyone can open the login page of such an address, so choose a longer password.

## 2. Turn on phone access

On the computer, open the board, click “Settings” and find “Phone access”:

1. Enter the address of the tunnel and a password of at least 10 characters, then click “Save”.
2. Switch on “Turn on phone access”.
3. To hand out work from the phone, also switch on “The phone may put assistants to work”.

Open the address in the phone's browser and enter the password. A login lasts 30 days. With the browser's “Add to Home Screen” it opens like an app.

## 3. What the phone can do

| What | First switch only | Both switches |
| --- | --- | --- |
| Read the whole board, leave messages in the room, tick off the plan, send stickers | yes | yes |
| Put an assistant to work with one line, allow or refuse a step, stop them, make a decision | no | yes |
| Change how often they ask, the folder they work in, or phone access itself | on the computer | on the computer |

Tap “Voice” to speak instead of typing. The phone browser's own speech service turns it into text, the board records nothing, and nothing is sent until you press send. If the browser has no such service, use the microphone on the keyboard.

## 4. Good to know

- The computer has to be on and online. Once it sleeps, the phone cannot reach the board, so turn off sleep while plugged in before a longer trip.
- Forgot the password? Enter a new one on the computer and click “Save”. A new password, or switching phone access off, logs every phone out at once.
- After 5 wrong tries in a row there is a 30-second wait, and each further miss makes it longer, up to 15 minutes.
- `Use the direct board address` means that the address in the settings differs from the one opened on the phone, or that phone access is still off.
- If port 443 already serves something else, use `tailscale serve --bg --https=8443 8780` and add `:8443` to the address on the phone. The settings accept the address with or without the port.
