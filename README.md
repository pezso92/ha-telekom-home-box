# Telekom Home Box Monitor

<img src="custom_components/telekom_home_box/brand/icon.png" width="96" alt="Telekom Home Box Monitor ikon">

[English guide](README.en.md) · [Legújabb kiadás](https://github.com/pezso92/ha-telekom-home-box/releases/latest)

Nézd meg a Magyar Telekom Sagemcom F@ST 5670 és 5670 V2 optikai routered adatait közvetlenül a Home Assistantban. Az integráció a helyi hálózaton olvas adatokat, a router beállításait nem módosítja.

Ez egy közösségi projekt, a Telekom és a Sagemcom nem hivatalos terméke. A valódi eszközökön végzett teljes körű tesztelés még hátravan.

## Mit láthatsz a Home Assistantban?

A megjelenő érzékelők a router firmware-étől és a hozzáférési jogoktól függenek.

- Az aktív WAN-interfész: elsődleges, mobil tartalék vagy mindkettő leállva. Ez a router által jelentett állapot, az internet elérhetőségét nem igazolja. Ha mindkettő aktív, az elsődlegest mutatja.
- Internetforgalom összesen és aznap
- Az elsődleges WAN letöltési és feltöltési átlagsebessége Mbit/s-ban, két sikeres lekérdezés között
- Üzemidő, újraindítások és csatlakozott eszközök száma
- Opcionális eszközlista a router által jelentett nevekkel és kapcsolattípusokkal
- Optikai kapcsolat állapota, jelszint, adóteljesítmény, hőmérséklet, feszültség és lézeráram
- Ethernet-portok állapota, adat- és hibaszámlálói
- Wi-Fi-rádiók állapota és csatornája
- Optikai jelminőség, ha a router érvényes küszöbértékeket is közöl

A router által nem közölt adatokhoz nem készül érzékelő. Egyes diagnosztikai érzékelők alapból le vannak tiltva. Ezeket a Home Assistant entitáslistájában kapcsolhatod be.

<!-- ha-marketplace:exclude-start -->
## Telepítés a Marketplace-ből

Home Assistant 2026.11-től a **Marketplace** kezeli a közösségi integrációkat. A korábbi HACS-telepítések és egyéni tárolók automatikusan átkerülnek.

1. Nyisd meg a **Beállítások → Marketplace** oldalt.
2. Ha a katalógusban megtalálod a **Telekom Home Box Monitor** nevet, nyisd meg. Amíg a tároló nincs a katalógusban, a jobb felső **Hozzáadás hivatkozásból** (Add from link) menüben add meg a [GitHub-tárolót](https://github.com/pezso92/ha-telekom-home-box), majd válaszd a **Hozzáadás** lehetőséget. Ha típust kér, válaszd az **Integration** típust. A hivatkozásból való hozzáadáshoz GitHub-fiókot kell csatlakoztatnod.
3. Nyisd meg a tároló oldalát, majd válaszd a **Telepítés** lehetőséget. Ha a HA újraindítást kér, indítsd újra a Home Assistantot a javítási értesítésből.
4. A telepítés után általában megnyílik a beállítás. Ha bezártad, menj a **Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása** menübe, és keress rá a **Telekom Home Box Monitor** névre.
5. Add meg a router helyi címét és a webes felület belépési adatait. Az alapértékek `192.168.1.1` és `admin`. Ha nálad eltérnek, írd át őket.

A 2026.11 előtti HA-verziókon a HACS **Egyéni tárolók** (Custom repositories) menüjében add hozzá ugyanezt a GitHub-tárolót **Integration** kategóriával. Töltsd le az integrációt, indítsd újra a HA-t, majd add hozzá a 4–5. lépés szerint.

<!-- ha-marketplace:exclude-end -->

A HTTPS kapcsolót csak akkor használd, ha a router HTTPS-en érhető el, és a tanúsítványa ellenőrizhető.

## Kézi telepítés

Másold a `custom_components/telekom_home_box` mappát a Home Assistant konfigurációs könyvtárának `custom_components` mappájába. Indítsd újra a Home Assistantot, majd add hozzá az integrációt a fenti 4–5. lépés szerint.

## Kapcsolati adatok módosítása

Az **Eszközök és szolgáltatások** oldalon a Telekom Home Box Monitor menüjében válaszd az **Újrakonfigurálás** lehetőséget. Itt módosíthatod a címet, a felhasználónevet, a jelszót és a HTTPS-beállítást. Üres jelszómező esetén a jelenlegi jelszó marad. Az integráció ellenőrzi, hogy ugyanahhoz a routerhez csatlakozik.

## Jelminőség és irányítópult

A jelminőség a router által jelentett küszöbértékeket használja. A küszöbön vagy azon kívül lévő érték kritikus, a küszöbtől legfeljebb 1 dB-re lévő érték figyelmeztetés, a többi normál. Ez tájékoztató besorolás. Érvényes küszöbértékek nélkül nem készül jelminőség-érzékelő.

Saját irányítópulthoz használhatod a [kompakt mintakártyát](docs/dashboard.yaml). A teljes YAML-t add hozzá kézi kártyaként. A kártya magyar feliratokat használ, és automatikusan megkeresi az engedélyezett entitásokat. A kapcsolat állapotát a router jelenti, ez önmagában nem igazolja az internet elérhetőségét.

Az eszköznevekhez az integráció eszközoldalán engedélyezd a **Csatlakozott eszközök részletei** érzékelőt. Alapból ki van kapcsolva. A lista csak az aktív eszközöket tartalmazza, amennyiben a router közli az aktivitást. A név és a kapcsolattípus a firmware-től függően hiányozhat. Az érzékelő külön IP- vagy MAC-cím mezőt nem közöl. A névben felismert IP- és MAC-címeket kitakarja. A gyakori, kötőjeles és aláhúzásos IP-formákat is szűri. A felismerés nem teljes körű, és egyes névrészleteket is kitakarhat. A nevek a HA aktuális állapotában láthatók, a `devices` attribútumot a Recorder nem naplózza. A Home Assistant többi felhasználója és az állapotváltozásokat figyelő integrációk hozzáférhetnek az aktuális listához.

A **WAN-kapcsolat változása** eseményentitás automatizmusokhoz használható. A `primary`, `backup` és `offline` eseménytípus az új állapotot jelzi. Az attribútumok az előző és az új állapotot tartalmazzák. Induláskor, szüneteltetéskor és ismeretlen állapot után az első ismert mérés csak új alapot állít be. A router által jelentett állapot nem igazolja az internet elérhetőségét.

## A router webes felületének használata

Az 5670 egyes firmware-verziói egyszerre csak egy munkamenetet engednek. A webes belépés megszakíthatja a Home Assistant lekérdezését.

1. Az integráció eszközoldalán kapcsold be a **Router-hozzáférés szüneteltetése** kapcsolót. Várd meg, amíg bekapcsolt állapotot jelez.
2. Ezután lépj be a router webes felületére.
3. Ha végeztél, jelentkezz ki a routerből, majd kapcsold ki a szüneteltetést.

A kézi szüneteltetés újraindítás után is megmarad. Ha a router érvényteleníti a HA munkamenetét, az integráció tartósan szüneteltet, és a Javítások oldalon jelzi ezt. Foglaltság, belépési zárolás vagy nem igazolt be- illetve kijelentkezés esetén 10 perc múlva újrapróbálja a lekérdezést. A sikeresen kiolvasott adat megmarad, ha csak a kijelentkezés bizonytalan. A késleltetés újraindításkor megszűnik. A webes belépés előtt kézzel szüneteltess, mert a router nem feltétlenül jelzi előre, hogy másik munkamenet aktív.

## Ha nem sikerül a csatlakozás

- Ha telepítés után nem találod az integrációt, ellenőrizd a Marketplace **Telepítve** listáját, majd az **Integráció hozzáadása** keresőjét. Ha továbbra sincs ott, nézd meg a **Beállítások → Rendszer → Naplók** alatt a `telekom_home_box` hibákat, és ellenőrizd a Home Assistant verzióját.
- Ellenőrizd a router helyi címét és a belépési adatokat. A Home Assistantnak el kell érnie a routert.
- Az 5670 egyszerre csak egy bejelentkezést enged. Amíg a router webes felületén be vagy jelentkezve, az érzékelők elérhetetlenek lehetnek. Ha végeztél, jelentkezz ki. Kijelentkezés nélkül a router kb. 5 perc után zárja le a munkamenetet.
- Ha a webes felület foglaltságot jelez, várj néhány másodpercet, vagy tiltsd le átmenetileg az integrációt.
- Sikertelen belépés vagy ideiglenes zárolás után ne próbálkozz gyorsan egymás után.
- Ha továbbra sem működik, [nyiss hibajegyet](https://github.com/pezso92/ha-telekom-home-box/issues). Írd meg a modellt, a firmware verzióját és a hibaüzenetet. Jelszót, sorozatszámot, MAC- vagy IP-címet és teljes routerválaszt ne ossz meg.

## Adatvédelem és működés

Az interfésznevekben felismert IP- vagy MAC-cím esetén az integráció először másik biztonságos interfésznevet keres. Ha nincs ilyen, vagy a tartalék név másik interfészével ütközik, sorszámozott nevet és azonosítót használ. A sorszám a router által visszaadott interfészsorrendtől függhet. A korábbi, címet tartalmazó entitásbejegyzések a HA entitáslistájában megmaradhatnak.

Az integráció SHA-512 belépést és csak olvasási kéréseket használ, majd minden lekérdezés után megpróbál kijelentkezni. A belépési adatokat a Home Assistant konfigurációs tárhelye tárolja. HTTP esetén a helyi kapcsolat titkosítatlan, ezért megbízható hálózaton használd. Az integráció nem küld adatot külső szolgáltatásnak, és a router nyilvános IP-címét nem tárolja.

A sebesség az elsődleges WAN összesített bájtszámlálóinak különbségéből és az eltelt időből számított átlag. Az alapbeállítással körülbelül 3 perces átlagot mutat. Az első mérésnél, számláló-visszaállítás, újraindítás, szüneteltetés vagy WAN-váltás után új mérési pár szükséges. A mobil tartalék sebességét ez a két érzékelő nem méri.

Az alapértelmezett frissítési idő 180 másodperc. Az integráció beállításaiban 60–3600 másodperc közé állíthatod. Minden lekérdezés egy bejelentkezéssel jár, ezért ne állítsd a szükségesnél rövidebbre.

Az integráció saját ikont is tartalmaz. A helyi márkaképek megjelenítését a Home Assistant 2026.3-as és újabb verziói támogatják. A részleteket a [Home Assistant útmutatója](https://contributors.home-assistant.io/blog/2026/02/24/brands-proxy-api/) ismerteti.

### Optikai jel trendje

Az optikai vételi jelszintből interfészenként **jelromlás** problémaszenzor és egy alapból letiltott **jelszintcsökkenés** diagnosztikai érzékelő készül, ha elegendő mérés áll rendelkezésre. A számítás az utolsó 60 perc első és utolsó három mérésének mediánját hasonlítja össze. A két medián időpontja között legalább 15 percnek kell eltelnie. Legalább 2 dB csökkenésnél a problémaszenzor bekapcsol, 1 dB vagy kisebb csökkenésnél kikapcsol. A trendhez legalább hat mérés kell.

Szüneteltetés, lekérdezési hiba, újraindítás, leállt optikai kapcsolat vagy hosszú mérési szünet után a számítás újrakezdődik. A hosszú frissítési időköz miatt előfordulhat, hogy nincs elegendő mérés. A trend tájékoztató jellegű, és idővel visszaállhat akkor is, ha az alacsonyabb jelszint tartós marad. Az abszolút jelminőséget a router küszöbértékeiből számított külön érzékelő mutatja.

### Optikai jel trendje

Az optikai vételi jelszinthez elegendő mérés után jelromlás-problémaszenzor és alapból letiltott diagnosztikai jelszintcsökkenés-érzékelő készül. A számítás a 60 perces ablak első felének és utolsó három mintájának mediánját hasonlítja össze. A medián időpontjai között legalább 15 perc szükséges. A jelzés 2 dB csökkenésnél bekapcsol, 1 dB vagy kisebb csökkenésnél kikapcsol. Jelzéskor a kiinduló szint rögzül. 24 óra után az alap újraindul, így a tartósan alacsony új szinthez idővel alkalmazkodik.

A 30 másodpercen belüli frissítés az előző mintát cseréli. Rövid lekérdezési hibák alatt a minták megmaradnak. Szüneteltetés, újraindítás, leállt optikai kapcsolat vagy hosszú mérési szünet után a számítás újrakezdődik. A megengedett szünet három frissítési időköz + 120 másodperc. 11 percnél hosszabb frissítési időköznél nem biztosítható elegendő minta. A trend lassú romlást kihagyhat, ezért az abszolút jelminőség külön érzékelőn látható.

## Kísérleti rendszeradatok

Ha a firmware elérhetővé teszi a memóriaadatokat, az integráció az összes, szabad és használt memóriát KiB-ban, a használatot százalékban mutatja. A felhasznált memória az összes és a szabad memória különbsége. A gyorsítótár beszámítása firmware-függő, ezért ez a becslés magasabb lehet. Az 1, 5 és 15 perces terhelési átlag dimenzió nélküli érték. Az 5 és 15 perces szenzor, valamint a CPU-kihasználtság alapból letiltott.

A rendszeradatok elérhetősége a 5670 V2 firmware-étől függ. A hőmérséklet egyelőre csak a letölthető integrációdiagnosztikában szerepel, ha a router közöl ilyen adatot. A név és állapot szűrt, a teljes routerválasz nem kerül a diagnosztikába. A CPU- és hőmérsékletértékek valódi eszközön még ellenőrzésre szorulnak.

A rendszeradatok külön, legfeljebb 15 másodperces lekérdezést kapnak. Ha nem érkezik válasz, a többi szenzor adatai megmaradnak. A memória natív egysége KiB, a Home Assistant számára javasolt megjelenítési egység MiB.

Ha a köteg helyett egyenkénti olvasás szükséges, az időtúllépés előtt beérkezett rendszeradatok megmaradnak. A diagnosztika ezt `partial` állapottal jelzi.

## Tesztelés és fejlesztés

A kliens működését szimulált XMO-válaszokkal teszteltük. Az alapul szolgáló Python-kliens a Magyar Telekom 5670-et SHA-512 móddal jelöli. Az optikai mezők értelmezését egy valódi 5670 V2-ről [nyilvánosan megosztott mintaadattal](https://github.com/hagyopatrik/ha-sagemcom-wan) is összevetettük. A valódi 5670 és 5670 V2 eszközök teljes körű ellenőrzése még szükséges, különösen a mobil tartalékra váltás esetén.

A teszteléshez Python 3.13 és `homeassistant==2025.12.5`, vagy Python 3.14 és `homeassistant==2026.12.3`, továbbá `sagemcom_api==1.7.0`, `pytest`, `pytest-asyncio` és `ruff` szükséges. Futtasd a `python -m pytest -q` és `ruff check custom_components tests` parancsokat.

A projekt a [python-sagemcom-api](https://github.com/iMicknl/python-sagemcom-api) kliensre épül. Az optikai mezők értelmezéséhez a [sagemcom_fast_exporter](https://github.com/hairyhenderson/sagemcom_fast_exporter) forrása szolgált támpontként. A projekt [MIT licencű](LICENSE).
