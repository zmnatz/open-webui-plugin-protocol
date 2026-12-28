# Open WebUI Portal for Home Assistant

> A trial. It is not an owpp plugin, and it may move to its own repository.

A Home Assistant custom integration that puts live dashboards on [Portal](https://github.com/open-webui/portal) screens. Ask for them through any voice satellite or Assist chat:

> Show the front lock, the garage and the weather on the kitchen tablet.

![A dashboard with six live tiles](screenshot.png)

- **Each paired viewer is a device,** with a connection sensor, the dashboard it shows, a button to clear it and a notify entity for messages.
- **Values stay live without AI.** Changes arrive within about two seconds. A page that stops getting updates says "Not live" after about three minutes.
- **An assistant can only show what it can see:** the entities exposed to Assist.
- **Screens are shared.** Before each update the integration checks that its own page is still showing. When another agent has put up a page, it stops.

## Install

You need Home Assistant 2026.10 or later, a running Portal server, and an Assist agent that uses an LLM.

1. In Home Assistant, install the **Terminal & SSH** app and open it. Paste:

   ```sh
   mkdir -p /config/custom_components && cd /config/custom_components && rm -rf openwebui_portal && curl -fsSL https://github.com/zmnatz/open-webui-plugin-protocol/archive/refs/heads/develop.tar.gz | tar xz --strip-components=3 "open-webui-plugin-protocol-develop/home-assistant/custom_components/openwebui_portal" && ls openwebui_portal/manifest.json
   ```

   It ends by printing `openwebui_portal/manifest.json`. Without a terminal, copy `custom_components/openwebui_portal` from this folder to `/config/custom_components/` yourself.
2. Restart Home Assistant.
3. In Portal's Admin (`/admin`) > API Keys, create a key named `Home Assistant` and select the viewers it may use.
4. In Home Assistant, go to Settings > Devices & services > Add integration > **Open WebUI Portal**. Enter Portal's address and the key.
5. Give each viewer's device an area. "Show it here" then works from a satellite in the same room.
6. In Settings > Voice assistants, open the assistant's conversation agent and check that **Device control** is on. That is where the tools appear.

**Update:** repeat steps 1 and 2. **Remove:** delete the integration in Settings, then the `openwebui_portal` folder, and restart.

The Marketplace cannot install it from here: it checks a repository's latest release, not `develop`, and needs `custom_components/` at its root.

A key for selected viewers sees only those, so add a newly paired viewer to the key in Admin. With the admin key new viewers appear on their own, but that key can manage all of Portal.

## Ask for

| Say | What happens |
| --- | --- |
| "Make a dashboard called Morning with the weather and my commute on the kitchen tablet" | Saves it and shows it, with a tile for each entity |
| "Add the garage to Morning" | Changes it on every screen that shows it |
| "Show Morning in the hall" | Shows a saved dashboard, by screen or area |
| "Design a page that looks like our house, with the lock and the lights" | The agent writes the page itself. Slower, so better typed than spoken |
| "Put 'dinner is ready' on the kitchen tablet" | A message over the screen for 15 seconds |
| "Clear the kitchen tablet" | Clears it, and keeps the dashboard |

## Automations

`openwebui_portal.make_dashboard`, `show_dashboard` and `delete_dashboard` do the same from automations. They can use any entity, exposed or not.

```yaml
action: openwebui_portal.show_dashboard
data:
  name: Morning
  device_id: <the viewer's device>
```

With `html`, `make_dashboard` shows your own page. `<span data-entity="lock.front"></span>` becomes that entity's live state, and `data-attribute` picks an attribute.

## Limits

- Pages only show things; nothing on them can be tapped yet.
- The weather tile shows current conditions, not the forecast.
- Portal is an alpha project, so an update there can break this.

## Test

`./test.sh` runs the tests against a real Portal server, which it starts with `uvx`. The test harness trails Home Assistant by a release or two.
