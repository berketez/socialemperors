![Social Empires](templates/img/logo.png "Social Empires logo")

The Social Empires preservation project by the Social Emperors team.
This project is dedicated to preserving this Flash game so that it's not lost to time.

> **About this fork (`berketez/socialemperors`, branch `mac`)**
>
> This fork adds a macOS app and some gameplay work on top of the `nerroth-rewrite` branch.
> It is not part of the upstream project and the Social Emperors team does not support it: please report problems with it here, not on their Discord.
>
> - **macOS app** (`macos/`): a double-click app (Swift + WebKit + Ruffle 0.8.0 with a bundled Python server). Saves go to `~/Library/Application Support/SocialEmpires`. Build with `macos/build.sh`, install with `macos/install.sh`; details in `macos/README.md` (Turkish).
> - **Widescreen 1.4.07 client** (`SocialEmpires1.4.07sec_wide.swf`): the game uses the whole window, in the game's own full-screen layout. `tools/widescreen/` shows how it was made: every change is a replaced method body in p-code.
> - **Gameplay**
>   - The home-map quest chain is back. The princess camp comes first, then the chapters after it. The 1.0.1–1.4.07 clients no longer started any chapter and sold the camps on every load. Chapters 14–29 start without errors but were not all played through.
>   - Smarter units in battle:
>     - Units fight back when they are attacked.
>     - Idle allies nearby come to help.
>     - After a kill, archers pick their next target from where they stand.
>     - A unit with no path to its target tries the nearest enemies instead.
>     - A defender that stopped on its way back to its post no longer stays deaf.
>   - Tournaments in the arena against bot empires.
>   - 60 bot empires for PvP.
>   - A cheat panel for local single player.
>   - The game's own "finish now" buttons offer a paid speed-up of 1/4/8/24 hours. It is applied at once, without reloading the game.
>   - A "skip tutorial" option.
  - Empire list: delete an empire (its files are moved to `saves/deleted/`, "Geri al" brings it back); two empires can no longer have the same name.
  - Music and sound effect volume sliders (the game itself only turns them on and off).
>   - Timers keep running while the app is closed.
> - **Fixes**
>   - The rotate button works again on buildings whose sprite has only one direction: the building is mirrored.
>   - Free buys (quest camps, idle trolls) no longer give xp on every load.
>   - 89 game texts that showed as `[id]-KEY` placeholders now have English text.
>   - Survival map 2 is restored: it had been overwritten by a copy of map 1 in `d59ae7e9fa` / `8687eded47`.
  - Reload, empire list and quit send the game's last commands (unit moves too) at once instead of waiting a fixed time that could miss them.
  - A barracks queue keeps its timing after a unit comes out: the next speed-up is no longer refused (the game used to reload), and no unit is ready for free after a reload.
  - When a save can't be written (disk full), the game's retry no longer reports it as saved.
> - Three commits from KamelK31's PR #48 are included, with his authorship: safe saves, desync fixes, and optional no-regeneration.
> - Made by Berke Tezgöçen with Claude (AI). Licensed GPL-3.0, like the upstream project.

[![Downloads](https://img.shields.io/github/downloads/AcidCaos/socialemperors/total?label=downloads%40all)](../../releases/latest)
[![Discord](https://img.shields.io/discord/984545703558783016?logo=discord&label=Discord&color=blue)](https://discord.gg/zW5gSbQJBw)

---

## Latest Release

| Version | Release date | Source | Download |
| --- | --- | --- | --- |
| **alpha 0.04a** | September 26, 2025 | :label: [tag](../../releases/tag/0.04a) | :package: [Bundle](../../releases/download/0.04a/social-emperors_0.04a.zip) |

:information_source: For older versions check [this](RELEASES.md).

## Reporting Bugs and Contacting

:speech_balloon: Check our [Discord group](https://discord.gg/zW5gSbQJBw)

:paw_prints: The project [Contributors](../../contributors)

## How to Install on Windows

- Download a flash-compatible browser. :flashlight: **Recommended:** [FlashBrowser](https://github.com/radubirsan/FlashBrowser/releases/latest). Alternatives can be found [here](FLASH.md).
- Download the latest Bundle version from the [Latest Release](#latest-release) section.
- Extract the downloaded zip file to a suitable location.

## How to Play

- Run the *social-emperors* executable.
- Open your flash browser and navigate to `http://127.0.0.1:5050/`.

:information_source: To play on GNU/Linux check [this page](LINUX.md).

## Tools

:penguin: [Social Empires on GNU/Linux](LINUX.md)

:flashlight: [Flash Continuation](FLASH.md) documentation

## On archives and accessibility to digital heritage

- [Exemption to PCCPSACT](https://www.federalregister.gov/documents/2018/10/26/2018-23241/exemption-to-prohibition-on-circumvention-of-copyright-protection-systems-for-access-control), exemptions to the provision of the Digital Millennium Copyright Act (“DMCA”). 
- [EFGAMP](https://efgamp.eu/), the European Federation of Video Game Archives, Museums and Preservation projects.
- [UNESCO PERSIST Programme](https://unescopersist.org/), helps ensure that digital information can continue to be accessed in the future.
- [The Internet Archive](https://archive.org/), a digital library of Internet sites and other cultural artifacts in digital form.
- [BlueMaxima's Flashpoint](https://bluemaxima.org/flashpoint/), the webgame preservation project.
- [Adobe Flash Player Archive](https://archive.org/download/flashplayerarchive/), the Adobe Inc. archive.org Flash Player Archive.

---

## License [![GPL v3](https://img.shields.io/badge/GPL%20v3-blue)](http://www.gnu.org/licenses/gpl-3.0)

```
Social Empires preservation project.
Copyright (C) 2022  The Social Emperors team
See the GNU General Public License <https://www.gnu.org/licenses/>.
```
