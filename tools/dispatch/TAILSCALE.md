# The board on the phone through Tailscale: the way there

For the dispatcher, who goes through it **with** the person. This is an outline, not steps to click: the console changes, so open the official page of a point when you come to it and lead by what is there today. One point per message; ask what the person sees.

The end: the phone opens the live board from anywhere, nobody else does, and the phone reaches nothing else on the computer. The board stays on `127.0.0.1`; `tailscale serve` on the same computer hands it on over https inside the person's private network.

`dispatch page --mode tailscale` checks what code can see and names what is missing; run it after each point. Until all is right it changes nothing. You only read (`tailscale status`): the person installs, signs in, agrees and changes settings.

## What must be true, and why

| In the end | Why | Who, and where to read |
| --- | --- | --- |
| Tailscale is on the computer and on the phone, both signed in with one account that has two-step sign-in | whoever has the account has the network | the person: [install](https://tailscale.com/docs/install), [quickstart](https://tailscale.com/docs/how-to/quickstart). On a Mac take the Standalone variant |
| The price suits them | the free plan is for non-commercial use | the person decides: [pricing](https://tailscale.com/pricing) |
| The computer has a neutral name, set **before** https | the name goes into a public list of certificates for ever | the person: [machine names](https://tailscale.com/docs/concepts/machine-names) |
| MagicDNS and HTTPS certificates are on | without them there is no name and no https | the person agrees: [MagicDNS](https://tailscale.com/docs/features/magicdns), [https](https://tailscale.com/docs/how-to/set-up-https-certificates) |
| A new device needs approval | a stolen sign-in does not get in by itself | the person: [device approval](https://tailscale.com/docs/features/access-control/device-management/device-approval) |
| The access rules are **only** "the phone → this computer, tcp:443" | by default every device reaches every open port of the others; a rule that allows everything, left beside it, cancels it | the person: [grants](https://tailscale.com/docs/features/access-control/grants). You prepare the text with their two addresses |
| `serve` hands the root of the address to the board | the check prints the exact command, with the port | the person runs it: [serve](https://tailscale.com/docs/features/tailscale-serve). Never `funnel`: that is the open internet |

The rule, whole; it takes the place of everything in the editor. A person who already uses Tailscale for something else has rules of their own: add to them instead, and say what stays open.

```json
{
  "hosts": { "phone": "<the phone's 100.… address>", "computer": "<the computer's 100.… address>" },
  "grants": [ { "src": ["phone"], "dst": ["computer"], "ip": ["tcp:443"] } ]
}
```

A second Mac that shall open the board and help with agents ([MACHINES.md](MACHINES.md)) is one more grant and nothing more: `{ "src": ["helper"], "dst": ["computer"], "ip": ["tcp:22", "tcp:443"] }`, with its address in `hosts`. The way back, computer → helper, is not needed.

## Where people get stuck

- The questions after the sign-up change nothing: any answer will do.
- Access controls: the JSON editor is needed, not the form for one rule.
- A button "Disable MagicDNS" at the bottom of the page means it is on.
- A phone runs one VPN at a time; on a Mac another program of this kind (Twingate, a company's VPN) can clash: [other VPNs](https://tailscale.com/docs/reference/faq/other-vpns).
- The first opening may take up to a minute: the certificate is being made.
- About every half a year Tailscale asks to sign in again.

## The check at the end

The person, on the phone with Wi-Fi **off**:

1. Tailscale on: the link from `dispatch page` opens. They put it on the home screen.
2. Another port of the computer (`http://<address>:5000` with its 100.… address, or any that is open) does not answer. It answers — the access rule does not work: they switch Tailscale off on the computer until it does.
3. Tailscale off: the board does not load anew. The browser may still show its own offline copy with the time of the last update; that is not the board. For the same reason a lost phone keeps what it has shown.

Code cannot see the access rule and the approval of devices, so points 1–3 are the only proof.

## Another page beside the board

A second local page of the person can stand at the same address by a path, `https://<name>/notes/`. The access rule stays as it is: the phone still needs only port 443.

1. The page has a door of its own, as the board has: it listens on `127.0.0.1` only, accepts only this `Host` and the owner's `Tailscale-User-Login`, has a secret in its link, and checks `Origin` for everything that changes something. The board's door does not guard it.
2. The person says it is theirs: `dispatch page --also /notes=8500`. Without this the check takes it for a stranger and gives no link to the board.
3. The person runs `tailscale serve --bg --set-path /notes 8500`; `dispatch page` checks both.

To take one page off and leave the others: `tailscale serve --https=443 --set-path=/notes off`, then `dispatch page --also /notes=off`. Never `reset`: it takes off everything.

What it means: for the phone's browser a path is one site with the board, so code on that page runs with the same rights as the board's own. Declare only the person's own pages that run nothing foreign. A page that shows or runs what others wrote needs another port, which is another site for the browser, and one more port in the access rule; the check does not accept that today.

## The way back

`dispatch page --mode local`: the phone is refused at once. Besides, the person can take the board off `serve` (the command is in the answer). A lost phone: they remove it in the console, then `dispatch page --new-link`.
