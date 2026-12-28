# Telekom Home Box Monitor

[English documentation](README.en.md)

Egyéni Home Assistant-integráció a Magyar Telekom Sagemcom F@ST 5670 / 5670 V2 optikai átjárójának helyi, csak olvasási célú felügyeletéhez. Nem hivatalos Telekom- vagy Sagemcom-termék.

## Mit jelenít meg?

Az elérhető mezőkből hoz létre entitásokat. A firmware-től és a hozzáférési jogoktól függően az alábbiak jelenhetnek meg.

- Üzemidő, újraindítások száma, csatlakozott eszközök száma.
- Optikai kapcsolat állapota, fogadott jelszint, adóteljesítmény, hőmérséklet, feszültség.
- Optikai és Ethernet-adatszámlálók, hibaszámlálók, Ethernet-kapcsolatok állapota.
- Wi-Fi-rádiók állapota és csatornája.
- Optikai jelminőség, ha az átjáró érvényes alsó és felső küszöböt is közöl.

A hiányzó mezőkből nem készül szenzor. Az opcionális diagnosztikai entitások egy része alapból le van tiltva az entitáslistában, ott kapcsolható be.

A jelminőség a router által jelentett küszöbökből számolódik. A küszöbön kívüli vagy azzal egyező érték kritikus, a küszöbtől legfeljebb 1 dB-re lévő érték figyelmeztetés, a többi normál. Ez tájékoztató jellegű besorolás. Küszöbök nélkül nincs jelminőség-érzékelő.

## Telepítés HACS-szal

1. A HACS felületén nyisd meg a jobb felső menüt, majd az Egyéni tárolók (Custom repositories) részt.
2. Add hozzá a https://github.com/pezso92/ha-telekom-home-box címet Integration kategóriával.
3. Töltsd le a Telekom Home Box Monitor integrációt, majd indítsd újra a Home Assistantot.
4. A Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása alatt keresd a Telekom Home Box Monitor nevet.
5. Add meg a router helyi címét, a felhasználónevet és a jelszót. A cím például `192.168.1.1`, szükség esetén porttal. A HTTPS kapcsolót csak akkor jelöld be, ha a router webes felülete HTTPS-t használ és a tanúsítványa ellenőrizhető.

A HACS alapértelmezett katalógusába való felvétel nincs elbírálva. Az egyéni tárolóként történő telepítéshez nincs szükség katalógusba vételre.

## Kézi telepítés

Másold a `custom_components/telekom_home_box` mappát a Home Assistant konfigurációs könyvtárának `custom_components` mappájába. Indítsd újra a Home Assistantot, majd add hozzá az integrációt a felületen.

## Működés és adatvédelem

Az integráció helyben kommunikál a routerrel, SHA-512 belépést és csak olvasási műveleteket használ. Minden lekérdezés után megkísérli a kijelentkezést. A 5670 egyes firmware-verziói kevés párhuzamos munkamenetet engednek, ezért a router webes felületét zárd be, ha munkamenetkorlátot jelez. Hibás belépés után várj az újrapróbálással.

Az alapértelmezett lekérdezési időköz 180 másodperc. Az integráció beállításainál 60–3600 másodperc közé állítható. A jelszót a Home Assistant konfigurációs tárhelye tárolja. HTTP esetén a helyi kapcsolat titkosítatlan, ezért megbízható hálózaton használd. A kód nem küld adatot külső szolgáltatásnak, és nem módosít routerbeállításokat.

A képen látható DOCSIS-csatornaértékek az optikai 5670-re nem alkalmazhatók. A kapcsolat állapotát a router jelenti, ez önmagában nem igazolja az internet elérhetőségét. A Home Assistantban létrehozhatsz saját irányítópultot az érzékelőkből. Egy egyszerű példa a `docs/dashboard.yaml` fájlban található.

## Tesztelési állapot

A Python API dokumentációja a Magyar Telekom 5670-et SHA-512 móddal jelöli. A helyi tesztek szimulált XMO-válaszokkal ellenőrzik a kliens működését. Valódi 5670-en és 5670 V2-n végzett végponttól végpontig tartó teszt még szükséges. A firmware-ek eltérhetnek, különösen az optikai mérőszámok tekintetében.

Hibajelentésnél add meg a modellt, a firmware verzióját és a hibát. Jelszót, sorozatszámot, MAC- vagy IP-címet, teljes routerválaszt ne tegyél nyilvánossá.

## Fejlesztés

Python 3.13 és Home Assistant 2025.12.5 a tesztelési alap. Telepítsd a `homeassistant==2025.12.5`, `sagemcom_api==1.7.0`, `pytest`, `pytest-asyncio` és `ruff` csomagokat, majd futtasd a `python -m pytest -q` és `ruff check custom_components tests` parancsokat.

A megvalósítás a [python-sagemcom-api](https://github.com/iMicknl/python-sagemcom-api) kliensre épül. Az optikai mezők értelmezéséhez a [sagemcom_fast_exporter](https://github.com/hairyhenderson/sagemcom_fast_exporter) nyilvános forrása szolgált támpontként. A projekt MIT licencű.
