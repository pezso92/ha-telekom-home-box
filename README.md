# Telekom Home Box Monitor

<img src="custom_components/telekom_home_box/brand/icon.png" width="96" alt="Telekom Home Box Monitor ikon">

[English guide](README.en.md) · [Legújabb kiadás](https://github.com/pezso92/ha-telekom-home-box/releases/latest)

Nézd meg a Magyar Telekom Sagemcom F@ST 5670 és 5670 V2 optikai routered adatait közvetlenül a Home Assistantban. Az integráció a helyi hálózaton olvas adatokat, a router beállításait nem módosítja.

Ez egy közösségi projekt, a Telekom és a Sagemcom nem hivatalos terméke. A valódi eszközökön végzett teljes körű tesztelés még hátravan.

## Mit láthatsz a Home Assistantban?

A megjelenő érzékelők a router firmware-étől és a hozzáférési jogoktól függenek.

- Az aktív WAN-interfész: elsődleges, mobil tartalék vagy mindkettő leállva. Ez a router által jelentett állapot, az internet elérhetőségét nem igazolja.
- Internetforgalom összesen és aznap
- Üzemidő, újraindítások és csatlakozott eszközök száma
- Optikai kapcsolat állapota, jelszint, adóteljesítmény, hőmérséklet, feszültség és lézeráram
- Ethernet-portok állapota, adat- és hibaszámlálói
- Wi-Fi-rádiók állapota és csatornája
- Optikai jelminőség, ha a router érvényes küszöbértékeket is közöl

A router által nem közölt adatokhoz nem készül érzékelő. Egyes diagnosztikai érzékelők alapból le vannak tiltva. Ezeket a Home Assistant entitáslistájában kapcsolhatod be.

## Telepítés HACS-szal

1. Nyisd meg a **HACS** felületét, majd a jobb felső menüben az **Egyéni tárolók** (Custom repositories) részt.
2. Add hozzá a [GitHub-tárolót](https://github.com/pezso92/ha-telekom-home-box), és kategóriának válaszd az **Integration** lehetőséget.
3. Keresd meg a **Telekom Home Box Monitor** integrációt, töltsd le, majd indítsd újra a Home Assistantot.
4. A **Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása** menüben keresd meg a **Telekom Home Box Monitor** nevet.
5. Add meg a router helyi IP-címét és a router webes felületéhez tartozó belépési adatokat. Az alapértelmezett cím `192.168.1.1`, a felhasználónév `admin`. Ha nálad eltérnek, írd át őket.

A HTTPS kapcsolót csak akkor használd, ha a router HTTPS-en érhető el, és a tanúsítványa ellenőrizhető. A tároló jelenleg nincs a HACS alapértelmezett katalógusában, ezért kell egyszer egyéni tárolóként hozzáadni.

## Kézi telepítés

Másold a `custom_components/telekom_home_box` mappát a Home Assistant konfigurációs könyvtárának `custom_components` mappájába. Indítsd újra a Home Assistantot, majd add hozzá az integrációt a fenti 4–5. lépés szerint.

## Jelminőség és irányítópult

A jelminőség a router által jelentett küszöbértékeket használja. A küszöbön vagy azon kívül lévő érték kritikus, a küszöbtől legfeljebb 1 dB-re lévő érték figyelmeztetés, a többi normál. Ez tájékoztató besorolás. Érvényes küszöbértékek nélkül nem készül jelminőség-érzékelő.

Saját irányítópulthoz használhatod a [minta Markdown-kártyát](docs/dashboard.yaml). A mintában szereplő entitásazonosítót cseréld a saját érzékelőd azonosítójára. A kapcsolat állapotát a router jelenti, ez önmagában nem igazolja az internet elérhetőségét.

## Ha nem sikerül a csatlakozás

- Ellenőrizd a router helyi címét és a belépési adatokat. A Home Assistantnak el kell érnie a routert.
- Az 5670 egyszerre csak egy bejelentkezést enged. Amíg a router webes felületén be vagy jelentkezve, az érzékelők elérhetetlenek lehetnek. Ha végeztél, jelentkezz ki. Kijelentkezés nélkül a router kb. 5 perc után zárja le a munkamenetet.
- Ha a webes felület foglaltságot jelez, várj néhány másodpercet, vagy tiltsd le átmenetileg az integrációt.
- Sikertelen belépés vagy ideiglenes zárolás után ne próbálkozz gyorsan egymás után.
- Ha továbbra sem működik, [nyiss hibajegyet](https://github.com/pezso92/ha-telekom-home-box/issues). Írd meg a modellt, a firmware verzióját és a hibaüzenetet. Jelszót, sorozatszámot, MAC- vagy IP-címet és teljes routerválaszt ne ossz meg.

## Adatvédelem és működés

Az integráció SHA-512 belépést és csak olvasási kéréseket használ, majd minden lekérdezés után megpróbál kijelentkezni. A belépési adatokat a Home Assistant konfigurációs tárhelye tárolja. HTTP esetén a helyi kapcsolat titkosítatlan, ezért megbízható hálózaton használd. Az integráció nem küld adatot külső szolgáltatásnak, és a router nyilvános IP-címét nem tárolja.

Az alapértelmezett frissítési idő 180 másodperc. Az integráció beállításaiban 60–3600 másodperc közé állíthatod. Minden lekérdezés egy bejelentkezéssel jár, ezért ne állítsd a szükségesnél rövidebbre.

Az integráció saját ikont is tartalmaz. A helyi márkaképek megjelenítését a Home Assistant 2026.3-as és újabb verziói támogatják. A részleteket a [Home Assistant útmutatója](https://contributors.home-assistant.io/blog/2026/02/24/brands-proxy-api/) ismerteti.

## Tesztelés és fejlesztés

A kliens működését szimulált XMO-válaszokkal teszteltük. Az alapul szolgáló Python-kliens a Magyar Telekom 5670-et SHA-512 móddal jelöli. Az optikai mezők értelmezését egy valódi 5670 V2-ről [nyilvánosan megosztott mintaadattal](https://github.com/hagyopatrik/ha-sagemcom-wan) is összevetettük. A valódi 5670 és 5670 V2 eszközök teljes körű ellenőrzése még szükséges, különösen a mobil tartalékra váltás esetén.

A teszteléshez Python 3.13, `homeassistant==2025.12.5`, `sagemcom_api==1.7.0`, `pytest`, `pytest-asyncio` és `ruff` szükséges. Futtasd a `python -m pytest -q` és `ruff check custom_components tests` parancsokat.

A projekt a [python-sagemcom-api](https://github.com/iMicknl/python-sagemcom-api) kliensre épül. Az optikai mezők értelmezéséhez a [sagemcom_fast_exporter](https://github.com/hairyhenderson/sagemcom_fast_exporter) forrása szolgált támpontként. A projekt [MIT licencű](LICENSE).
