# CW Station – ohjelman käyttöohje

Versio 0.13.0 · 2026-12-28 · AGPL-3.0-or-later

Tietokoneohjelma, jolla CW-yhteydet onnistuvat ilman omaa sähkötystaitoa. [DeepCW](https://github.com/e04/deepcw-engine) tulkitsee vastaanotetun äänen tekstiksi, ja samasta ikkunasta kirjoitettu teksti lähtee radioon WiFi-keyerin kautta. Vaatimukset: `CW-asema – vaatimusmäärittely.md`.

![CW Station 0.5.0](screenshot-0.5.0.png)

## Projektin osat

| Kansio | Sisältö |
| --- | --- |
| `cwstation/` | Ohjelma (Python + PySide6): RX, TX, ydin, GUI |
| `firmware/cwkeyer-esp8266/` | WiFi-keyerin firmware (Wemos D1 mini) ja protokolla |
| `hardware/` | Kytkentäkaaviot |
| `rx/deepcw/` | M0-kokeilun komentorivityökalut: tulkki, benchmark, vertailu |
| `docs/` | Vaatimusmäärittely, tämä käyttöohje, viestiskeemat (`messages.md`) |
| `packaging/` | Windows- ja Linux-paketointi (PyInstaller) |
| `tests/` | Automaattiset testit |
| `third_party/deepcw-engine/` | DeepCW-malli v2 (MIT); upstream-versio ja tarkistussummat tiedostossa `UPSTREAM` |

## Uutta versiossa 0.13.0

**Lokitetut QSO:t GridTrackeriin.** Tallennettu QSO lähtee heti myös GridTracker2:een ja näkyy sen kartalla. Asetukset → *GridTracker* → *Send logged QSOs to GridTracker* (oletuksena pois).

- GridTracker2:ssa: *Settings → General → Receive ADIF UDP Broadcasts For Logging* päälle, portti 2333. Jos GridTracker on toisella koneella, vaihda *Address*-kenttään sen IP-osoite.
- **Lokaattori QRZ.comista:** jos QSO:ssa ei ole lokaattoria, ohjelma hakee sen QRZ.comista ennen lähetystä. Tämä vaatii QRZ-tunnuksen ja *XML Logbook Data* -tilauksen. Kuultu tai kirjoitettu lokaattori voittaa aina. Jos lokaattoria ei löydy tai QRZ ei vastaa 25 sekunnissa, QSO lähtee ilman sitä.
- Haettu lokaattori menee vain GridTrackeriin. ADIF-loki ja Wavelog saavat QSO:n kuten ennenkin.
- Lokaattoria ei haeta tunnuksille, joissa on etu- tai jälkiliite (`OH2BH/P`, `DL/OH2BH`), koska QRZ kertoo kotipaikan; `/QRP` ei haittaa. QRZ:n pelkkää maan tai osavaltion keskipistettä ei käytetä.
- GridTracker välittää QSO:t eteenpäin niihin lokeihin, jotka sen *Logging*-välilehdellä on valittu. Jos Wavelog on niiden joukossa, kytke se pois toisesta ohjelmasta.
- UDP ei kuittaa: tilarivin *sent* ei todista, että GridTracker oli käynnissä. Puuttuvat QSO:t voi ladata GridTrackeriin `cwstation.adi`-tiedostosta.

## Uutta versiossa 0.12.0

**Radion ohjaus myös Flrigin kautta.** Asetukset → *Radio (CAT)* → *Connection*: valitse *Hamlib rigctld* (kuten ennenkin) tai *Flrig*. Taajuuden seuranta, viritys taajuuskentästä, *Zero*, *Narrow* ja *Test connection* toimivat kummallakin.

- Määritä radio ensin Flrigissä ja pidä Flrig käynnissä. Osoite on tavallisesti `127.0.0.1` ja portti 12345; portti vaihtuu itsestään, kun vaihdat yhteyden tyyppiä. Muut ohjelmat, esim. Fldigi, voivat käyttää samaa Flrigiä yhtä aikaa.
- *Narrow* valitsee radion suotimista leveimmän, joka mahtuu asetuksen leveyteen (tai kapeimman, jos mikään ei mahdu). Pois kytkettäessä palautetaan aiempi leveys, tai 500 Hz, jos sitä ei tiedetä.
- Jos radiossa on Flrigissä kaksi suodinsäädintä (ala- ja yläraja), *Narrow* ei koske niihin, vaan tilarivi pyytää säätämään suotimen Flrigissä.

**QSO:n tiedot oikein lokiin.**

- **Alkuaika** (`TIME_ON`) on nyt ensimmäinen lähetyksesi vastaasemalle. Aiemmin se oli hetki, jolloin ensimmäinen teksti kuului edellisen QSO:n jälkeen, joten pitkän kuuntelun jälkeen aika saattoi olla tunteja väärin. Jos et lähetä ohjelmalla, alkuaika on hetki, jolloin tunnus valittiin.
- **Kun vastaasema vaihtuu, edellisen aseman tiedot poistuvat** (nimi, QTH, raportit, exchange). Yhden merkin ero tunnuksessa tulkitaan korjaukseksi, jolloin tiedot säilyvät. Tunnuskentän tyhjennys tyhjentää koko QSO:n.
- **Kuunnellessa vastaasema on viimeksi kuultu asema.** Ensimmäinen lähetyksesi lukitsee sen, kunnes QSO tallennetaan tai tyhjennetään, kutsut uudelleen CQ:ta tai lähetyksestäsi on 30 minuuttia. Klikattu tai kirjoitettu tunnus pysyy aina.
- **Contest, S&P:** exchange poimitaan vain tekstistä, joka kuului oman kutsusi jälkeen. Ennen toinen Enter saattoi tallentaa numeron, jonka asema oli lähettänyt jollekin toiselle.
- **Useampia tunnuksia tunnistetaan:** numerolla alkavat ja numeroon päättyvät etuliitteet (`9A1AA`, `2E0ABC`, `S51AB`, `E71A`) sekä erikoistunnukset (`OH100SRAL`). Radiomalleja (`FT991A`) ja lokaattoreita (`KP20LE`) ei tulkita tunnuksiksi.

**Vastaanotto kestää pitkät istunnot.**

- Äänikortin kello tahdistetaan jatkuvasti tietokoneen kelloon. Aiemmin ne erkanivat hitaasti (ja lepotilassa kerralla), jolloin oma sivuääni saattoi lopulta näkyä vastaaseman tekstinä ja pysäyttää CQ-toiston.
- Jos äänikortti irtoaa, tekstivirtaan tulee ilmoitus, ja vastaanotto jatkuu itsestään, kun kortti on taas kiinni.
- *Zero* ja RST-ehdotus seuraavat työskenneltävää asemaa myös virityksen jälkeen: laskuri alkaa alusta, kun radio siirtyy (CAT), kun klikkaat toisen aseman tunnusta, tai kun edellinen asema on ollut hiljaa 90 s eikä yhteys ole kesken.

**Muuta.**

- Wavelogin osoitteen voi antaa ilman `https://`-alkua. Aiemmin sellainen osoite pysäytti lähetyksen ilman ilmoitusta.
- Lukukelvottomasta asetustiedostosta jää kopio (`settings-broken-….json`), ja ohjelma kertoo siitä. Aiemmin oletusasetukset korvasivat sen.
- CQ-toisto ei enää käynnisty kahtena, kun painiketta painaa nopeasti pois ja päälle.
- Asennuspaketista poistettiin osat, joita ohjelma ei käytä: Qt:n QML-, PDF- ja verkko-osat, ohjelmallinen OpenGL ja onnxruntimen toinen kopio.
- Korjaus: jos rigctld vastasi taajuuskyselyyn virheellä (esim. radio pois päältä), radion ohjaus pysähtyi, kunnes ohjelma käynnistettiin uudelleen. Nyt se yrittää uudelleen 5 sekunnin välein.

## Uutta versiossa 0.11.0

**Lyhenteiden selitykset.** Vastaanotetun tekstin tavallisimmat CW-lyhenteet ja Q-koodit selitetään suoraan tekstivirrassa harmaalla kursiivilla: `THERES SOME QSB (signal fading) PLS (please) QRS (send slower)`. Päälle ja pois: Asetukset → *Station* → *Explain CW abbreviations* (oletuksena päällä). Muutos koskee heti uutta tekstiä.

- Sama lyhenne selitetään kerran rivillä, ja toistosta (`CQ CQ CQ`) vain viimeinen.
- Kysymysmuodoilla on oma selityksensä: `QRL` = *frequency is busy*, `QRL?` = *is the frequency in use?*
- `K`, `R` ja `HI` selitetään vain, kun yhteys on selvä (esim. `K` tunnuksen jälkeen). Sanojen `NAME`, `OP` ja `QTH` jälkeistä sanaa ei selitetä, koska se on nimi tai paikka.
- Selitykset näkyvät vain näytöllä. Tekstiloki, QSO-kentät ja ADIF saavat tekstin sellaisena kuin se lähetettiin. Omia lähetyksiä ja harmaata esikatselua ei selitetä.
- Selitykset ovat kielitiedostossa `cwstation/i18n/en.json` avaimilla `abbr.<LYHENNE>`. Uuden lyhenteen saa lisäämällä rivin.

## Uutta versiossa 0.10.0

**Radion ohjaus (CAT) Hamlibin rigctld:n kautta.** CW Station lukee taajuuden ja moodin radiosta ja osaa myös asettaa ne. Ohjelma puhuu vain Hamlibin `rigctld`-verkkoprotokollaa, joten mikä tahansa Hamlibin tukema radio käy (esim. Xiegu G90 DE-19:n kautta), samoin verkossa oleva CAT-boksi, joka puhuu samaa protokollaa.

- Käynnistä `rigctld` PC:llä, esim. `rigctld -m <malli> -r COM5 -s 19200`. Mallinumero löytyy komennolla `rigctl -l`. Ilman radiota voi kokeilla Hamlibin testiradiolla: `rigctld -m 1`.
- Asetukset → *Radio (CAT)*: päälle, osoite (oletus `127.0.0.1`, portti 4532), lukuväli, *Narrow*-painikkeen kaistanleveys ja radion CW-sävelkorkeus. *Test connection* lukee taajuuden ja moodin kerran.
- Työkalurivin *CAT*-merkki on vihreä, kun yhteys on auki (klikkaus avaa asetukset). Taajuuskenttä seuraa radiota 10 Hz:n tarkkuudella, joten bändi, contest-dupet ja ADIF-loki saavat taajuuden suoraan radiosta. Kun kirjoitat kenttään taajuuden ja painat Enter (tai käytät nuolia), radio siirtyy sille. Vieressä näkyvät moodi ja kaistanleveys.
- **Zero** (Ctrl+B) siirtää VFO:n niin, että työskenneltävä asema kuuluu omalla sävelkorkeudellasi (nollalyönti). Siirtymä on mitattu taajuusero (Δ Hz); CW-R-moodissa siirto tehdään toiseen suuntaan. Jos radion sivuääni ei kuulu äänikortille, vertailuna käytetään asetuksen CW-sävelkorkeutta.
- **Narrow** kytkee kapean suotimen (oletus 300 Hz) ja pois kytkettäessä radion normaalin CW-kaistan.
- Jos `rigctld` sulkeutuu tai radio sammuu, ohjelma yrittää uudelleen 5 sekunnin välein. Ilman CAT:ia taajuus kirjoitetaan käsin kuten ennenkin.

## Uutta versiossa 0.9.0

**Contest-moodi.** Valikko → *Contest mode* (Ctrl+Shift+C) kytkee kilpailutilan päälle. Ensimmäisellä kerralla aukeaa Asetukset → *Contest*, jossa kilpailulle annetaan nimi (esim. `CQ-WW-CW`) ja exchange.

- **Yksi malli kaikille kilpailuille.** *Exchange sent* on vapaa teksti muuttujineen: `5NN {NR}` (juokseva numero), `5NN 16` (CQ-zone), `5NN {NR} {MYLOC}` jne. *Exchange received* kertoo, missä järjestyksessä vastaasema lähettää kenttänsä: `RST NR`, `RST ZONE`, `RST NR LOC`… `RST` ja `NR` tunnistetaan (myös lyhennetyt numerot `5NN TT1`), muut nimet ovat vapaata tekstiä. Vastaanotettu exchange poimitaan tulkitusta tekstistä QSO-rivin *Exch*-kenttään, ja sitä voi korjata käsin.
- **Juokseva numero** `{NR}` = kilpailun lokissa olevien QSO:iden määrä + 1, joten se säilyy ohjelman uudelleenkäynnistyksen yli, eikä kesken jäänyt QSO kuluta numeroa. *Cut numbers* lähettää 0:n T:nä ja 9:n N:nä (`TT1` = 001). Seuraava numero näkyy QSO-rivillä (*NR TT3*).
- **Oma ADIF-tiedosto per kilpailu:** lokikansio/`contest-<NIMI>-<VUOSI>.adi` (tai asetuksissa annettu tiedosto). Tietueisiin tulevat `CONTEST_ID`, `STX`, `STX_STRING`, `SRX` ja `SRX_STRING`, joten tiedosto käy sellaisenaan kilpailulokin lähetykseen tai Wavelogiin. Tavallinen `cwstation.adi` ei muutu. Kilpailun QSO:t näkyvät myös tunnuspaneelin *worked before* -tiedoissa.
- **Dupe-tarkistus:** jos asema on jo kilpailun lokissa (oletuksena samalla bändillä), Call-kenttä muuttuu punaiseksi ja viereen tulee *DUPE*.
- **Run ja S&P.** QSO-rivin oikean reunan painike (tai Ctrl+R) vaihtaa tilaa: *RUN* = kutsut CQ:ta, *S&P* = vastaat muiden CQ:ihin. Vieressä kilpailun nimi, QSO-määrä ja tahti viimeisen tunnin ajalta.
- **Enter lähettää seuraavan vaiheen** (kuten N1MM:n *Enter Sends Message*), kun syöttörivi on tyhjä, tai kun painat Enteriä Call- tai Exch-kentässä. Syöttörivillä lukee koko ajan, mitä seuraava Enter tekee.
  - Run: ei tunnusta → CQ (F1); tunnus → exchange (F2); exchange vastaanotettu → TU (F3) ja QSO lokiin; exchangea ei vielä tullut → AGN? (F7).
  - S&P: klikkaa tunnusta tekstissä → Enter kutsuu omalla tunnuksella (F4); exchange vastaanotettu → oma exchange (F6) ja QSO lokiin. Dupea ei kutsuta ensimmäisellä Enterillä, vaan tilarivi varoittaa; toinen Enter kutsuu silti.
  - Jos korjaat tunnusta exchangen lähettämisen jälkeen, Enter lähettää exchangen uudelleen korjatulle tunnukselle. Käsin painetut F2 (Run) ja F4 (S&P) vievät vaihetta eteenpäin samoin kuin Enter.
- **Omat makrot kilpailuun:** contest-tilassa F-painikkeet vaihtuvat kilpailumakroihin F1–F8 (CQ, Exch, TU, MyCall, HisCall, S&P Exch, AGN, NR?), joita voi muokata Contest-välilehdellä. `{EXCH}` = koko lähetettävä exchange, `{NR}` = numero. Tavalliset makrot palaavat, kun contest-tila kytketään pois. CQ-toisto käyttää kilpailun F1:tä.
- Ctrl+L (*Log*) tallentaa contest-tilassa QSO:n suoraan ilman QSO-ikkunaa.

**Vesiputouksen tasot: automaattinen tai käsisäätö.** Aiemmin väriskaala laskettiin yhdestä kohinatasosta koko 100–1500 Hz:n alueelle. Kun radion CW narrow -suodin rajasi äänen esim. 250 Hz:n kaistalle, suurin osa alueesta oli lähes hiljaista, kohinataso arvioitiin sen mukaan liian matalaksi, ja koko päästökaista näkyi saturoituneena, vaikka signaalit kuuluivat. Tulkintaan (DeepCW) tämä ei vaikuttanut, vain kuvaan.

- *Auto levels* (oletus) seuraa kohinatasoa taajuuskohtaisesti: päästökaistan kohina näkyy tummana ja CW kirkkaana suotimen leveydestä ja radion AGC:stä riippumatta, ja suotimen ulkopuoli pysyy mustana. Kohinataso laskee nopeasti ja nousee hitaasti (noin 10 s), joten avainnettu CW tai häipyminen ei nosta sitä. Tasainen kantoaalto (esim. birdie) himmenee taustaan noin 10–20 sekunnissa.
- Työkalurivin *Levels*-painike tai hiiren oikea klikkaus vesiputoukseen avaa säätimet: *Auto levels* päälle/pois, *Level* (autossa taustakohinan kirkkaus, käsisäädössä mustana näkyvä taso dBFS) ja *Contrast* (dB mustasta täyteen väriin; pienempi = heikot signaalit kirkkaampia). Käsisäätö alkaa siitä, mitä automaattinen näytti, joten kuva ei hyppää. *Reset to defaults* palauttaa oletukset. Asetukset tallentuvat.

**Makron muokkaus ennen lähetystä.** Hiiren oikea klikkaus makropainikkeeseen (tai Shift+F-näppäin) kopioi makron syöttöriville lähettämättä sitä. Muuttujat täytetään valmiiksi niiltä osin kuin ne tiedetään (`{CALL}` jää muuttujaksi, jos vastaasemaa ei vielä ole), joten tekstiin voi lisätä toistoja tai tervehdyksen ja lähettää Enterillä. Kursori asettuu viimeisen `DE`:n eteen, koska tervehdys (`GM`, `TNX FER CALL`) lisätään yleensä siihen. Jos syöttörivillä on jo tekstiä, makro lisätään kursorin kohdalle.

**Keyerin asetussivu yhdellä klikkauksella.** Työkalurivin vihreän *Keyer: connected* -merkin klikkaus avaa keyerin oman asetussivun selaimessa (`http://cwkeyer.local/` tai keyerin IP-osoite). Sivu on `cwkeyer-esp8266-human`-firmwaressa (ihmismäisen lähetyksen asetukset). Perusfirmwaressa `cwkeyer-esp8266` asetussivua ei ole, joten ohjelma kertoo sen ja tarjoaa ohjelman omia keyer-asetuksia. WinKeyerillä ja simulaattorilla klikkaus avaa suoraan Asetukset → *Keyer*.

## Uutta versioissa 0.7.0 ja 0.8.0

**Uusi DeepCW-malli (v2).** Tulkki käyttää DeepCW:n lokakuun 2026 mallia. Heikot signaalit tulkkautuvat selvästi paremmin (esim. −15 dB:n tasainen signaali: merkkivirhe 37 % aiemman 51 %:n sijaan), ja tulkinta vie noin puolet aiemmasta laskenta-ajasta. Uusi malli kuulee puhtaasta kohinasta joskus lyhyen kirjaimen, joten epävarmat merkit suodatetaan pois. Vertailu: `rx/deepcw/README.md`. Mallin lisenssi on nyt MIT; CW Station pysyy AGPL-3.0-or-later-lisenssissä.

**Tunnuspaneeli ja QRZ.com-haku.** Tekstivirran oikealle puolelle jäävä tyhjä tila on nyt tunnuspaneeli. Kun klikkaat tunnusta, se asettuu vastaasemaksi kuten ennenkin, ja paneeli näyttää sen tiedot QRZ.comista: nimi, QTH, maa, lokaattori, etäisyys ja suuntima omasta lokaattorista, lupaluokka, QSL-tavat (LoTW, eQSL, suora, manageri), CQ/ITU-vyöhykkeet ja kuva.

- *Use in QSO* kopioi etunimen, QTH:n ja lokaattorin QSO-kenttiin, joten `{NAME}`-makro ja loki saavat ne suoraan. *qrz.com* avaa aseman sivun selaimessa.
- Myös tekstistä tunnistettu vastaasema haetaan automaattisesti, kun tunnus on pysynyt samana 1,5 s (Asetukset → QRZ.com, voi kytkeä pois). Haut ja "ei löytynyt" -vastaukset muistetaan istunnon ajan, joten sama tunnus haetaan vain kerran.
- Paneelin alalaidassa on lista haetuista tunnuksista. Paneelin leveyttä voi säätää raahaamalla, ja sen saa piiloon valikosta tai Ctrl+K:lla.
- Asetukset → *QRZ.com*: käyttäjätunnus ja salasana sekä *Test connection*. Haku käyttää QRZ:n XML-rajapintaa. Ilmaisella tunnuksella saa nimen, paikkakunnan ja maan; *XML Logbook Data* -tilauksella myös lokaattorin, kuvan ja QSL-tiedot. Ilman tunnusta paneeli näyttää vain tunnuksen ja *qrz.com*-painikkeen. Väärää salasanaa ei yritetä uudelleen, koska QRZ lukitsee toistuvat epäonnistuneet kirjautumiset.
- Salasana tallentuu `settings.json`-tiedostoon selväkielisenä, kuten Wavelogin API-avainkin.

**Onko asema jo työskennelty (*worked before*).** Tunnuspaneeli kertoo samalla, löytyykö asema omasta lokista: *New station*, tai *Worked 3×*, bändit (nykyinen bändi lihavoituna) ja viimeisimmät QSO:t päivämäärineen, raportteineen ja nimineen. Jos asemaa ei ole vielä työskennelty nykyisellä bändillä, paneeli näyttää oranssina *New on 20m*. Tieto päivittyy, kun vaihdat taajuutta tai tallennat QSO:n.

- Lähteenä on ohjelman oma ADIF-tiedosto (`cwstation.adi`). Asetukset → *Log QSO* → *Also check worked before from* -kenttään voi lisätä toisen ADIF-tiedoston, esim. Wavelogista viedyn koko lokin. Sama QSO kahdessa tiedostossa lasketaan kerran.
- Tunnukset vertaillaan ilman etu- ja jälkiliitteitä: `OH2BH/P` ja `DL/OH2BH` ovat sama asema kuin `OH2BH`.
- Toimii ilman QRZ-tunnustakin.

**TUNE.** Työkalurivillä taajuuskentän vieressä oleva *TUNE*-painike (Ctrl+T) pitää avaimen alhaalla antennivirittimen säätöä varten. Vahingon välttämiseksi se vaatii kaksi painallusta: ensimmäinen muuttaa painikkeen keltaiseksi *Sure?*-tilaan, ja vasta toinen painallus 3 sekunnin sisällä aloittaa kantoaallon. Jos vahvistusta ei tule, painike palaa ennalleen; Esc peruu myös vahvistuksen. Kesto asetetaan kohdassa Asetukset → Keyer → *TUNE length* (1–10 s, oletus 5 s). Lähetyksen aikana painike on punainen (*TUNING*), ja yksi painallus tai Esc lopettaa heti. TUNE ei käynnisty kesken lähetyksen, ja se pysäyttää CQ-toiston. Teksti-lokiin jää rivi `[TUNE 5 s]`.

- **Oma WiFi-keyer** rajaa keston itse (enintään 10 s ja aina alle avaimen enimmäispainalluksen), joten kantoaalto katkeaa, vaikka yhteys tai ohjelma katoaisi.
- **WinKeyer:** laitteen *key immediate* -komennolla ei ole omaa aikarajaa, joten ohjelma vapauttaa avaimen ajastimella, STOPilla ja sulkiessaan. **Jos ohjelma kaatuu kesken TUNEn, WinKeyer jää lähettämään, kunnes USB irrotetaan.** Pidä TUNE lyhyenä ja sormi STOPilla.


**Päivitykset yhdellä klikkauksella.** Ohjelma tarkistaa käynnistyessään (enintään kerran vuorokaudessa) GitHubista, onko uudempi versio julkaistu. Jos on, ikkunan yläreunaan tulee sininen palkki: *CW Station 0.7.0 is available*, ja painikkeet *What's new*, *Update and restart*, *Skip this version* ja ✕ (myöhemmin). Valikossa on lisäksi *Check for updates…*.

- *Update and restart* lataa zipin (noin 85 Mt), tarkistaa sen SHA-256-tarkistussumman GitHubin julkaisemaa arvoa vasten, purkaa sen ohjelmakansion viereen ja käynnistää ohjelman uudelleen uutena versiona. Sulkeminen tapahtuu tavalliseen tapaan, eli STOP lähtee ensin.
- Vanha versio jää kansioon `CWStation.old` (esim. `C:\CWStation\CWStation.old`), josta sen voi palauttaa käsin. Jos kansion vaihto epäonnistuu, vanha versio palautetaan ja käynnistetään automaattisesti. Asetukset ovat `%APPDATA%\CWStation`-kansiossa, joten päivitys ei koske niihin. Päivityksen loki: `%APPDATA%\CWStation\update.log`.
- Päivitys ei käynnisty kesken lähetyksen, TUNEn tai CQ-toiston, ja tallentamattomasta QSO:sta kysytään ensin.
- Ohjelma lataa vain tämän projektin GitHub-julkaisuista ja vain, jos julkaisussa on tarkistussumma. Muuten palkki tarjoaa vain julkaisusivun avaamista.
- Yhden klikkauksen päivitys vaatii, että ohjelmakansio on kirjoitettavissa ilman ylläpitäjän oikeuksia (esim. `C:\CWStation`, ei *Program Files*). Lähdekoodista ajettaessa (`python -m cwstation`) palkki ohjaa julkaisusivulle; päivitä silloin `git pull`illa.
- Asetukset → *Station*: *Check for updates at start-up* ja *Include test versions (pre-releases)*. Molemmat ovat oletuksena päällä, koska kaikki 0.x-versiot julkaistaan testiversioina.

**Wavelog-korjaus.** Wavelogin onnistunut vastaus sisältää kentän `adif_errors` (arvo 0), ja ohjelma tulkitsi sanan "error" virheeksi. Ensimmäinen QSO meni siis Wavelogiin, mutta jäi silti jonoon. Uusintayritys hylättiin kaksoiskappaleena (HTTP 400 *Duplicate*), ja kaikki myöhemmät QSO:t jäivät jonoon sen taakse. Nyt:

- Vastaus tulkitaan Wavelogin JSON-kentistä (`status: created` / `abort` / `failed`) eikä tekstistä.
- Kaksoiskappale tarkoittaa, että QSO on jo Wavelogissa: se poistetaan jonosta, ja tilarivillä lukee *was already in the log*. Jonoon jumittuneet QSO:t lähtevät siis itsestään ensimmäisellä yrityksellä päivityksen jälkeen.
- Jos Wavelog hylkää yksittäisen tietueen muusta syystä, se siirretään tiedostoon `%APPDATA%\CWStation\wavelog-rejected.jsonl`, tekstivirtaan tulee ilmoitus, ja muut QSO:t lähtevät normaalisti.
- Väärä API-avain tai station profile, palvelinvika ja verkkokatko pitävät jonon tallessa kuten ennenkin.
- *Test connection* käyttää Wavelogin koeajoa (`POST /api/qso/true`), joten testi ei enää tallenna mitään.

## Uutta versiossa 0.6.0

**Tuki WinKeyer-laitteille.** Ohjelmaa voi nyt kokeilla millä tahansa K1EL WinKeyerillä tai sen kanssa yhteensopivalla laitteella (esim. K3NG WinKeyer-emuloinnissa) ilman tämän projektin omaa keyeriä. Asetukset → Keyer → *Keyer*: valitse *WinKeyer (serial)* ja sarjaportti.

- Host mode K1EL:n ohjeen mukaisesti: 1200 bit/s, 8 databittiä, ei pariteettia, 2 stop-bittiä, DTR päällä ja RTS pois. Avaus `00 02`, johon laite vastaa firmware-versiollaan.
- Merkkikohtainen kaiku otetaan käyttöön mode-rekisteristä (*serial echoback*), joten lähetetty teksti ilmestyy tekstivirtaan punaisena samalla tavalla kuin omalla keyerillä.
- Nopeus ja painotus menevät laitteelle lennossa, STOP tyhjentää puskurin (`0A`) ja katkaisee kesken olevan merkin, ja ikkunan sulkeminen sulkee host moden siististi.
- Prosignit (`<SK>`) lähetetään WinKeyerin *merge letters* -komennolla. Kaiussa ne näkyvät kahtena kirjaimena, koska laite kaiuttaa merkit erikseen.
- **Turvallisuusero, joka kannattaa tietää:** WinKeyerissä ei ole heartbeatia. Jos ohjelma kaatuu tai USB irtoaa, laite lähettää puskurinsa (128 merkkiä, 20 WPM:llä noin minuutti) loppuun. Ohjelma tyhjentää puskurin STOPissa, sulkemisessa ja portin kadotessa, mutta oman kaatumisensa varalta se ei voi tehdä mitään. Vaatimus SR-04 ei siis täyty WinKeyerillä, vaan sen tilalla on operaattorin valppaus tai laitteistoinen aikarajapiiri. Oma WiFi-keyer pysäyttää lähetyksen 3 sekunnissa myös tässä tilanteessa. Asetusikkuna muistuttaa tästä, ja aikarajakentät näkyvät harmaina, koska ne koskevat vain omaa keyeriä.

## Uutta versiossa 0.5.0

- **Signaalin voimakkuus ja RST-ehdotus:** ohjelma mittaa vastaaseman signaali-kohinasuhteen 500 Hz:n kaistassa ja ehdottaa siitä raportin. Ehdotus näkyy työkalurivillä muodossa `569 (+17 dB)` ja menee automaattisesti QSO:n *RST s* -kenttään, kunnes lähetät raportin itse — silloin oma lähetetty raportti voittaa. Mittaus on tarkistettu synteettisellä signaalilla välillä −6…+30 dB: virhe noin ±2 dB.
  - S-yksikkö on 6 dB: `+30 dB → S9`, `+18 → S7`, `+6 → S5`, `0 → S4`. Luettavuus R on 5, kun SNR on vähintään +6 dB, ja putoaa siitä 6 dB:n välein. T on aina 9.
  - **Tämä on arvio äänen perusteella, ei S-mittarin lukema:** AF-vahvistus, AGC ja suotimen leveys eivät vaikuta suhdelukuun, mutta antennin ja radion kalibrointia ohjelma ei tiedä. Tarkista ehdotus ennen lokitusta.
- **Vesiputouksen asemamerkit oikeassa laidassa:** jokaisen tulkitun aseman taajuudella on kolmio samalla värillä kuin aseman teksti, eli näkee suoraan, mistä kohtaa kaistaa merkit tulkitaan. Elävä voimakkain sävel siirtyi vasempaan laitaan valkoiseksi viivaksi.

## Uutta versiossa 0.4.0

DeepCW:n tulkinnasta ja äänestä irtoaa enemmän tietoa kuin pelkkä teksti. Versio 0.4.0 käyttää siitä kolme asiaa:

- **Vastaaseman nopeus ja *Match*-painike:** työkalurivi näyttää, montako sanaa minuutissa vastaasema lähettää. *Match* asettaa oman nopeuden samaksi yhdellä klikkauksella. Nopeus lasketaan tulkittujen merkkien aikajanasta (sovitus merkin alkuhetki vs. morsen yksikkömäärä), joten se toimii myös heikolla signaalilla, vaikka muutama merkki menisi väärin. Synteettisellä CW:llä virhe on alle 0,5 % välillä 13–35 WPM aina −10 dB:n signaali-kohinasuhteeseen asti.
- **Asemien erottelu sävelkorkeuden mukaan:** jokaisen tulkitun merkin sävelkorkeus mitataan (tarkkuus noin 1 Hz). Samassa suotimessa kuuluvat eri asemat päätyvät omille riveilleen ja omalla värillään (vihreä, violetti, ruskea), ja vesiputoukseen piirtyy pisteviiva kunkin aseman taajuudelle. Yksittäinen mittausvirhe ei riitä vaihtamaan asemaa, vaan vaihdon pitää kestää vähintään kolme merkkiä.
- **Δ Hz eli poikkeama nollalyönnistä:** ohjelma vertaa vastaaseman sävelkorkeutta oman lähetyksen sivuääneen ja näyttää eron hertseinä. `+20 Hz` tarkoittaa, että vastaasema kuuluu 20 Hz omaa sivuääntä korkeampana, eli VFO on 20 Hz sivussa. Näkyy vasta, kun ero on vähintään 10 Hz, ja vaatii että oma sivuääni kuuluu äänikortille.

## Uutta versiossa 0.3.0

- **QSO-ikkuna ja ADIF-loki:** *Log QSO* (Ctrl+L) avaa yhteenvedon, jossa kentät voi tarkistaa ennen tallennusta. Yhteys kirjoittuu ADIF-tiedostoon (oletus `Documents\CWStation\logs\cwstation.adi`, vaihdettavissa asetuksista).
- **Kenttien poiminta tekstistä:** ohjelma lukee vastaaseman tulkitusta tekstistä tunnuksen, RST:n (`RST 599` / `UR 579`), nimen (`NAME PEKKA` / `OP PEKKA`) ja QTH:n sekä lokaattorin. Oma lähetys jätetään huomiotta, paitsi että lähettämäsi RST tallentuu `RST_SENT`-kenttään. Poimitut kentät näkyvät työkalurivin alla ja niitä voi muokata.
- **Tunnusten tunnistus ja klikkaus:** tekstivirran tunnukset ovat linkkejä. Klikkaus asettaa tunnuksen nykyiseksi vastaasemaksi, jolloin `{CALL}`-makro ja loki käyttävät sitä.
- **Taajuus ja bändi:** työkalurivin taajuuskenttä (MHz) ratkaisee bändin automaattisesti (`FREQ` ja `BAND` ADIF-tietueeseen). Taajuus tallentuu asetuksiin, joten se säilyy käynnistysten yli.
- **Wavelog:** tallennettu QSO lähtee samalla Wavelogin API:in (`POST <url>/api/qso`). Asetuksissa on URL, API-avain, `station_profile_id` ja *Test connection*. Jos verkko tai palvelin ei vastaa, QSO jää jonoon (`%APPDATA%\CWStation\wavelog-queue.jsonl`) ja lähtee automaattisesti uudelleen 30 s välein. Tilarivi näyttää jonon pituuden.
- **CQ-toisto:** *CQ*-painike toistaa CQ-makroa valitulla välillä (oletus 8 s), kunnes vastaasema vastaa, painat STOPia tai kytket toiston pois.
- **Muokattavat makrot F1–F6:** asetusten *Macros*-välilehdellä. Makroissa toimivat `{MYCALL}`, `{CALL}`, `{NAME}`, `{QTH}`, `{RST}`, `{RSTR}`, `{MYNAME}`, `{MYQTH}`, `{MYLOC}`.

## Uutta versiossa 0.2.0

- **Vesiputous** DeepCW:n tapaan tekstivirran yläpuolella:
  - Aika kulkee vasemmalta oikealle ja taajuus 100–1500 Hz alhaalta ylös.
  - Katkoviivat rajaavat tulkin kaistan 400–1200 Hz.
  - Punainen palkki alareunassa näyttää omat lähetykset, joten näkee, kuka lähettää ja milloin.
  - Ikkunan pituus valitaan yläpalkista (6, 12, 18 tai 30 s). Vesiputouksen ja tekstin välistä rajaa voi vetää.
- **Oma lähetys yhdellä rivillä:** lähetyksen aikana TX-teksti pysyy yhdellä rivillä. Vastaanottimen tulkitsema oma sivuääni kirjoittuu harmaana `ref`-rivinä suoraan sen alle, eikä sekoitu vastaaseman tekstiin.
  - Omat ja vastaaseman merkit erotellaan merkkikohtaisesti. Näin ne erottuvat, vaikka vastaasema aloittaisi heti oman K:n jälkeen.
  - Lähetyksen alussa myöhässä tulkittu vastaaseman teksti lisätään edelliselle RX-riville TX-rivin yläpuolelle.
- **Nopeampi lopullinen teksti lähetyksen loputtua:** kun signaali loppuu, viimeinen sana vahvistetaan noin 1–2 s:ssa. Aiemmin se odotti sanaväliä tai jopa 20 s.
- **Tekstiloki:** oman lähetyksen sivuääni kirjoitetaan `REF`-riviksi TX-rivin perään.
- **Kehittäjätila:** `--sim-keyer` simuloi nyt myös radion äänen, eli kohinan ja keyer-simulaattorin sivuäänen, joten vesiputousta ja ref-riviä voi kokeilla ilman radiota.

## Ensimmäisen version sisältö

| Vaatimus | Toteutus |
| --- | --- |
| FR-RX-01 äänilähteen valinta | Asetukset → Audio, valinta tallentuu |
| FR-RX-02 viive alle 2 s | Esikatselurivi päivittyy noin sekunnin välein (synteettisessä testissä mediaani 0,75 s) |
| FR-RX-03 aikaleimatut tapahtumat | `rx.text` UTC-alku- ja loppuaikoineen |
| FR-RX-04 tasomittari ja varoitukset | Tilarivi: taso, sävelkorkeus, YLIOHJAUS / heikko / sävel kaistan ulkopuolella |
| FR-TX-01 tekstin syöttö | Syöttörivi + Enter. Rivi on muokattavissa ennen lähetystä. Jonossa oleva teksti näkyy punaisena rivinä |
| FR-TX-02 keyerin ohjaus | WebSocket JSON (PROTOCOL.md), heartbeat 1 s |
| FR-TX-03 merkkikohtainen kaiku | Lähetetyt merkit ilmestyvät tekstivirtaan punaisella sitä mukaa kuin keyer ne lähettää |
| FR-TX-04 nopeus ja painotus | WPM-valitsin (lennossa), painotus asetuksissa |
| FR-TX-05 kolme makroa | F1 CQ, F2 oma tunnus, F3 73 (0.3.0: myös F4 vastaus, F5 raportti, F6 QSL) |
| FR-TX-06 muokattavat makrot (0.3.0) | Asetukset → Macros: F1–F6, teksti ja painikkeen nimi |
| FR-TX-07 CQ-toisto (0.3.0) | CQ-painike toistaa CQ-makroa, väli asetuksissa; pysähtyy vastaukseen tai STOPiin |
| FR-CORE-01 asetukset | `%APPDATA%\CWStation\settings.json` |
| FR-CORE-02 tekstiloki | `Documents\CWStation\logs\cw-YYYY-MM-DD.txt`, RX/TX-rivit UTC-aikaleimoin |
| FR-CORE-03 QSO-kentät (0.3.0) | Tunnus, RST, nimi, QTH ja lokaattori poimitaan tekstistä; kenttäpalkissa muokattavissa |
| FR-CORE-04 ADIF-loki (0.3.0) | *Log QSO* (Ctrl+L) → ADIF 3.1.4 -tietue tiedostoon `cwstation.adi` |
| FR-CORE-05 Wavelog (0.3.0) | `POST <url>/api/qso`, uudelleenyritys jonosta 30 s välein |
| FR-CORE-06 tunnusten tunnistus (0.3.0) | Tekstivirran tunnukset ovat linkkejä; klikkaus asettaa vastaaseman |
| FR-RX-08 asemien erottelu (0.4.0) | Merkkikohtainen sävelkorkeus: eri asemat eri riveille ja väreille, merkinnät vesiputoukseen |
| FR-RX-09 nopeus ja taajuusero (0.4.0) | Vastaaseman WPM, *Match*-painike ja Δ Hz omaan sivuääneen |
| FR-RX-10 lyhenteiden selitykset (0.11.0) | Tekstivirrassa lyhenteen perässä, esim. `QRS (send slower)`; päälle/pois asetuksista |
| FR-CORE-13 GridTracker (0.13.0) | Tallennettu QSO ADIF-tietueena UDP:llä GridTracker2:een, puuttuva lokaattori QRZ.comista |
| FR-CORE-07 RST-ehdotus (0.5.0) | SNR 500 Hz:n kaistassa → raporttiehdotus työkaluriville ja QSO-kenttään |
| FR-TX-08 WinKeyer-tuki (0.6.0) | Sarjaportin host mode, kaiku, nopeus, STOP; valinta asetuksista |
| Viestin enimmäispituus | Yksi teksti tai makro saa kestää ilmassa enintään 60 s nykyisellä nopeudella (asetus 15–100 s, WiFi-keyerillä aina 10 s alle sen TX-rajan). Pidempää ei lähetetä lainkaan, ja teksti jää syöttöriville lyhennettäväksi. Syöttörivin vieressä näkyy lähetysaika / raja, punaisena kun raja ylittyy |
| SR-01 STOP | Aina näkyvä STOP-painike ja Esc mistä tahansa; keyer nostaa avaimen alle 3 ms:ssa |
| SR-02, SR-03 aikarajat | Keyer: avain alhaalla enintään 10,5 s, lähetys enintään 120 s ilman uutta tekstiä. Asetuksissa voi laskea |
| SR-04 yhteyskatkos tai kaatuminen | Keyer pysähtyy 3 s:ssa, jos ohjelmasta ei kuulu mitään, ja heti, jos yhteys katkeaa |
| SR-05 käynnistys ja sulkeminen | Yhteyden avautuessa lähetetään STOP. Ikkunan sulkeminen lähettää STOPin ennen kuin ohjelma sulkeutuu |
| SR-07 tilan näyttö | TX/RX-lamppu, keyerin yhteystila. Simulaattoritilassa keltainen varoituspalkki |
| NFR-08 kieli | Englanti; kielitiedostot `cwstation/i18n/*.json` |
| Vesiputous (0.2.0) | 100–1500 Hz, tulkin kaista ja omat lähetykset merkittyinä |
| UC13 oman lähetyksen viite (0.2.0) | `ref`-rivi TX-rivin alla näytöllä ja `REF`-rivi lokissa. Automaattinen vertailu ja varoitus puuttuvat vielä |

Automaattiset testit (`tests/`, 78 kpl) kattavat mm. STOP-painikkeen, Escin syöttörivillä, F1-makron, ikkunan sulkemisen kesken lähetyksen, yhteyskatkoksen, tekstilokin rivityksen, RX-tulkinnan WAV-tiedostosta, ref-rivin sijoittelun, omien ja vastaaseman merkkien erottelun, vesiputousdatan sekä 0.3.0:n osalta ADIF-muotoilun ja bänditaulukon, tunnusten tunnistuksen, kenttien poiminnan tekstistä, CQ-toiston ja Wavelog-lähetyksen (paikallinen testipalvelin, myös virhetilanne ja jono). Versiossa 0.4.0 mukaan tulivat nopeusarvion tarkkuus, sävelkorkeuden mittaus, kohinan hylkääminen sekä kahden aseman erottelu samasta äänitiedostosta, 0.5.0:ssa SNR-mittauksen tarkkuus tunnetulla signaalilla, RST-taulukko ja raporttiehdotuksen päätyminen QSO-kenttään, ja 0.6.0:ssa WinKeyer-protokolla kokonaisuudessaan protokollasimulaattoria vastaan (host moden avaus, kaiku, prosignit, STOP, nopeus, portin katoaminen).

## Rakentaminen (kehityskone, Windows)

Tarvitaan Python 3.12 (python.org) ja internet-yhteys. Projektikansiossa:

```
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

Skripti tekee seuraavat, 5–15 min:

1. Luo `.venv-build`-ympäristön ja asentaa riippuvuudet.
2. Ajaa testit.
3. Rakentaa ohjelman PyInstallerilla.
4. Ajaa valmiin ohjelman itsetestin: ikkuna näkyy noin 15 s, ja testi tarkistaa, että tulkinta ja lähetys toimivat.
5. Pakkaa tuloksen tiedostoksi `dist\CWStation-0.6.0-win64.zip`.

Vaihtoehto: GitHub Actions (`.github/workflows/build.yml`) rakentaa saman zipin ja lisäksi Linux-version. Rakennus käynnistyy Actions-välilehdeltä (*Run workflow*) tai versiotagista.

## Rakentaminen (Linux)

Ubuntu 22.04 tai uudempi, x86-64 tai ARM64 (esim. Raspberry Pi 4/5 64-bittisellä käyttöjärjestelmällä). Kerran:

```
sudo apt install python3-venv curl libportaudio2 libxcb-cursor0
```

Projektikansiossa:

```
bash packaging/build_linux.sh            # tai: bash packaging/build_linux.sh --skip-tests
```

Skripti tekee samat vaiheet kuin Windows-versio (oma ympäristö `.venv-build-linux`, testit, PyInstaller, itsetesti ilman ikkunaa) ja pakkaa tuloksen tiedostoksi `dist/CWStation-<versio>-linux-x64.tar.gz` (ARMilla `-linux-arm64`). Rakenna vanhimmalla Linuxilla, jota haluat tukea: tulos toimii sillä ja uudemmilla, ei vanhemmilla. GitHub rakentaa siksi Ubuntu 22.04:llä.

Ohjelma käyttää järjestelmän omaa PortAudio-kirjastoa ja ääniasetuksia (ALSA, PipeWire tai PulseAudio). Niitä ei pakata mukaan, koska pakattu ALSA-kopio ei löydä järjestelmän ääniliitännäisiä, jolloin äänilaitteita ei näy lainkaan.

Lähdekoodista ajo ilman rakentamista: `python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt && python -m cwstation`.

### Uuden version julkaisu

Asennetut ohjelmat löytävät uuden version vain, jos GitHub-julkaisussa on liitteenä täsmälleen `CWStation-<versio>-win64.zip` (Linuxilla `CWStation-<versio>-linux-x64.tar.gz`) ja versio on sama kuin tagissa. Helpoin tapa:

1. Nosta versionumero tiedostossa `cwstation/__init__.py` (`__version__ = "0.7.0"`) ja commitoi.
2. `git tag v0.7.0` ja `git push origin main v0.7.0`.
3. GitHub Actions ajaa testit, rakentaa Windows-zipin ja Linux-paketin, ajaa molempien itsetestit ja julkaisee releasen, jonka liitteinä ovat molemmat. Jos vain Linux-rakennus epäonnistuu, release julkaistaan silti Windows-zipillä. 0.x-versiot merkitään testiversioiksi (*pre-release*), ja julkaisutiedotteeseen kootaan commitit edellisestä versiosta. Tiedotetta voi muokata GitHubissa, ja ohjelman *What's new* näyttää sen.

Jos tagi ja `__version__` eivät täsmää, rakennus pysähtyy heti. Muuten asennetut ohjelmat tarjoaisivat samaa päivitystä loputtomasti. Käsin tehtävässä julkaisussa pätee sama: zipin nimen ja tagin version on oltava samat.

## Asennus radiokoneelle

1. Kopioi `CWStation-0.6.0-win64.zip` radiokoneelle ja pura se esimerkiksi kansioon `C:\CWStation`. Pythonia ei tarvita.
2. Käynnistä `CWStation\CWStation.exe`.
   - Windows SmartScreen voi varoittaa allekirjoittamattomasta ohjelmasta: *Lisätietoja → Suorita silti*.
   - Windowsin palomuuri voi kysyä verkkolupaa. Salli yksityiset verkot, jotta yhteys keyeriin toimii.
3. Avaa **CW Station → Settings…**:
   - **Station:** oma tunnus (tarvitaan makroihin), nimi, QTH, lokaattori.
   - **Audio:** DigiRigin äänitulo, yleensä *USB PnP Sound Device (MME)*. Jos taso tai ääni ei toimi, kokeile saman laitteen *Windows WASAPI*- tai *DirectSound*-versiota.
   - **Keyer:** valitse *WiFi keyer (this project)* ja osoite `ws://cwkeyer.local:81/`. Jos nimi ei löydy, käytä keyerin IP-osoitetta, esim. `ws://192.168.1.50:81/`. WinKeyer-laitteella valitse *WinKeyer (serial)* ja laitteen sarjaportti (esim. `COM5`).
   - **QSO (0.3.0):** ADIF-tiedoston polku (tyhjä = `Documents\CWStation\logs\cwstation.adi`), teho watteina ja CQ-toiston väli.
   - **Wavelog (0.3.0):** rasti *Enabled*, palvelimen osoite ilman `/api`-osaa (esim. `https://wavelog.example.com`), API-avain ja `station_profile_id` (Wavelogissa *Station Locations* -sivulla). Paina *Test connection*: se tarkistaa osoitteen, API-avaimen ja station profilen Wavelogin koeajotilassa (*dry run*), eikä lokiin tallennu mitään. (Ennen tätä korjausta testi tallensi QSO:n tunnuksella `TEST` 1.1.1970. Jos sellainen on Wavelogissa, sen voi poistaa.)
4. Keyerin tilan pitää muuttua vihreäksi (*Keyer: connected*), ja tilarivillä pitää näkyä äänitaso.

### Asennus Linuxiin

1. Asenna kirjastot: `sudo apt install libportaudio2 libxcb-cursor0`.
2. Pura paketti esimerkiksi kotikansioon: `tar xzf CWStation-0.7.0-linux-x64.tar.gz -C ~/`, jolloin ohjelma on `~/CWStation/CWStation`.
3. Valikkoon: `~/CWStation/install-menu-entry.sh` lisää *CW Station* -kuvakkeen sovellusvalikkoon (poisto: `--remove`). Skripti kertoo myös, jos jotain puuttuu.
4. WinKeyer USB-sarjaportissa: `sudo usermod -aG dialout $USER`, kirjaudu ulos ja takaisin. Portti on yleensä `/dev/ttyUSB0` tai `/dev/ttyACM0`.
5. Asetukset ovat kansiossa `~/.config/CWStation`, lokit oletuksena `~/Documents/CWStation/logs` (tai `~/CWStation/logs`, jos *Documents*-kansiota ei ole).
6. Äänilaitteet näkyvät Linuxilla nimillä kuten *USB PnP Sound Device: Audio (hw:2,0) (ALSA)*. PipeWire- tai PulseAudio-työpöydällä kokeile myös *pipewire*- tai *pulse*-laitetta, jos suora `hw:`-laite on toisen ohjelman varaama.
7. Päivitykset: sininen palkki kertoo uudesta versiosta, mutta yhden klikkauksen asennus toimii toistaiseksi vain Windowsilla. Linuxilla *Download page* avaa julkaisusivun: pura uusi paketti vanhan päälle.

## Käyttöönottotesti asemalla

Tee testit järjestyksessä. Radio tekokuormaan pienellä teholla, kunnes kohdat 1–8 ovat kunnossa.

| # | Testi | Hyväksytty kun |
| --- | --- | --- |
| 1 | Käynnistys | Keyer yhdistyy, rele ei naksahda, TX-lamppu harmaa |
| 2 | Äänitaso | CW:n aikana taso noin −30…−10 dBFS, ei YLIOHJAUS-varoitusta, sävel 400–1200 Hz |
| 3 | Kuuntelu (UC12) | Bändin CW näkyy mustana tekstinä UTC-aikaleimoin. Esikatselu (harmaa) päivittyy noin sekunnin välein |
| 4 | Lähetys | Kirjoita `TEST` ja paina Enter: punainen teksti ilmestyy merkki kerrallaan, TX-lamppu palaa, radio lähettää |
| 5 | Makrot | F1, F2 ja F3 lähettävät oikean tekstin omalla tunnuksella |
| 6 | STOP | Pitkä teksti, sitten STOP-painike ja uudelleen Esc syöttörivillä: lähetys katkeaa heti |
| 7 | Nopeus | WPM-valitsimen muutos kuuluu lähetyksessä 1–2 merkin viiveellä |
| 8 | Sulkeminen | Pitkä teksti ja ikkunan sulkeminen rististä: lähetys katkeaa heti |
| 9 | Yhteyskatkos | Pitkä teksti ja keyerin tai reitittimen virrat pois: lähetys katkeaa noin 3 s:ssa |
| 10 | Tekstiloki | *CW Station → Open log folder*: päivän tiedostossa RX- ja TX-rivit aikaleimoin |
| 11 | Kokonainen QSO (M1) | Yhteys tekokuormaan ja sitten ilmaan ilman muita ohjelmia |
| 12 | Vesiputous (0.2.0) | Bändin signaalit näkyvät viivoina oikealla sävelkorkeudella. Oman lähetyksen aikana alareunassa on punainen palkki |
| 13 | Ref-rivi (0.2.0) | Lähetyksen aikana TX-rivi pysyy yhtenäisenä, ja harmaa `ref`-rivi sen alla näyttää, miten oma sivuääni tulkittiin |
| 14 | Tunnuksen klikkaus (0.3.0) | Tekstivirran tunnuksen klikkaus siirtää sen *Call*-kenttään, ja F4 lähettää `<tunnus> DE <oma tunnus>` |
| 15 | Kenttien poiminta (0.3.0) | Vastaaseman `RST 599 NAME PEKKA QTH OULU` täyttää kentät ilman käsityötä |
| 16 | ADIF (0.3.0) | Taajuus työkaluriville, *Log QSO* → Ctrl+L, tarkista bändi ja paina *Log*. `cwstation.adi` sisältää tietueen, jonka esim. Wavelog tai LoTW-työkalu lukee |
| 17 | Wavelog (0.3.0) | Tallennettu QSO näkyy Wavelogissa muutamassa sekunnissa. Katkaise verkko, tallenna QSO, kytke verkko: QSO lähtee itsestään noin 30 s:ssa ja tilarivin jono tyhjenee |
| 18 | CQ-toisto (0.3.0) | CQ-painike toistaa makroa. Painikkeen napsautus uudelleen, STOP tai vastaaseman vastaus lopettaa toiston |
| 19 | Nopeus ja Match (0.4.0) | Työkalurivillä näkyy vastaaseman WPM parin sanan jälkeen. *Match* muuttaa oman nopeuden samaksi, ja muutos kuuluu lähetyksessä |
| 20 | Δ Hz (0.4.0) | Viritä VFO:ta 50 Hz sivuun: lukema muuttuu saman verran. Nollalyönnissä lukema katoaa (alle 10 Hz) |
| 21 | Kaksi asemaa (0.4.0) | Kun kaksi asemaa kuuluu samassa suotimessa eri sävelkorkeudella, ne erottuvat omille riveilleen eri värillä ja vesiputouksen oikeassa laidassa näkyy kaksi kolmiota |
| 22 | RST-ehdotus (0.5.0) | Vahvalla asemalla ehdotus on 579–599 ja kohinaan hukkuvalla 339–449. *RST s* -kenttä täyttyy ehdotuksella, ja kun lähetät itse `UR RST 599`, kenttään jää 599 |
| 23 | WinKeyer: yhteys (0.6.0) | Asetuksista *WinKeyer (serial)* ja portti. Tilapalkki muuttuu vihreäksi ja näyttää laitteen firmware-version |
| 24 | WinKeyer: lähetys (0.6.0) | `TEST` + Enter: teksti ilmestyy punaisena merkki kerrallaan sitä mukaa kuin laite lähettää, ja radio avainnetaan |
| 25 | WinKeyer: STOP (0.6.0) | Pitkä teksti, sitten STOP: lähetys katkeaa kesken merkin, eikä loppua lähetetä |
| 26 | WinKeyer: sulkeminen (0.6.0) | Pitkä teksti ja ikkuna kiinni: lähetys katkeaa heti. Sen jälkeen laite toimii taas omana keyerinään (host mode suljettu) |
| 27 | Vesiputous narrow-suotimella (0.9.0) | Radion CW narrow päälle: kaistan kohina näkyy tummana ja asemat kirkkaina, suotimen ulkopuoli mustana. *Levels* → *Auto levels* pois: käsisäätö alkaa samasta kuvasta |
| 28 | Makron muokkaus (0.9.0) | Hiiren oikea klikkaus F4:ään: teksti tulee syöttöriville lähettämättä, kursori ennen DE:tä. `GM` + Enter lähettää muokatun tekstin |
| 29 | Contest Run (0.9.0) | Contest mode päälle, nimi `TEST`, exchange `5NN {NR}`. Tyhjä Enter = CQ. Kun vastaasema kutsuu, Call täyttyy ja Enter lähettää `<call> 5NN TT1`. Kun numero tulee, Exch täyttyy ja Enter lähettää TU:n ja tallentaa: `contest-TEST-2026.adi`:ssä on `STX 1` ja oikea `SRX`, ja NR vaihtuu TT2:ksi |
| 30 | Contest S&P (0.9.0) | Ctrl+R → S&P. Klikkaa CQ:ta ajavan aseman tunnusta, Enter lähettää oman tunnuksen. Kun exchange tulee, Enter lähettää oman exchangen ja tallentaa |
| 31 | Dupe (0.9.0) | Sama asema uudelleen samalla bändillä: Call-kenttä punainen ja *DUPE*. S&P:ssä ensimmäinen Enter vain varoittaa. Toisella bändillä ei dupea |
| 32 | CAT-yhteys (0.10.0) | `rigctld` käyntiin, Asetukset → *Radio (CAT)* → *Test connection* näyttää radion taajuuden. Työkalurivin *CAT* vihreä, taajuus seuraa VFO:ta ja bändi vaihtuu |
| 33 | CAT-taajuuden asetus (0.10.0) | Kirjoita taajuuskenttään toinen taajuus + Enter: radio siirtyy sille. QSO:n ADIF-tietueessa on radion taajuus |
| 34 | Zero (0.10.0) | Vastaasema 50–150 Hz sivussa: *Zero* siirtää VFO:n, ja Δ Hz -lukema katoaa (alle 10 Hz). Toimii myös CW-R-moodissa (siirto toiseen suuntaan) |
| 35 | Narrow (0.10.0) | *Narrow* päälle: radion kaista kapenee asetuksen leveyteen, ja moodilukema näyttää sen. Pois: radion normaali CW-kaista. `rigctld` pois päältä: *CAT* punainen, ja yhteys palaa itsestään, kun `rigctld` käynnistetään uudelleen |
| 36 | Lyhenteet (0.11.0) | Vastaaseman `QRS` näkyy muodossa `QRS (send slower)`. Asetuksista pois: uusi teksti tulee ilman selityksiä. Tekstilokissa selityksiä ei ole |
| 37 | Flrig (0.12.0) | Flrig käyntiin, *Connection* → *Flrig*, *Test connection* näyttää taajuuden. Toista testit 32–35 Flrigin kautta, myös CW-R-moodissa |
| 38 | Alkuaika (0.12.0) | Kuuntele hetki, vastaa asemalle ja tallenna QSO: `TIME_ON` on ensimmäinen lähetyksesi, ei kuuntelun alku |
| 39 | Äänikortin irrotus (0.12.0) | Irrota DigiRigin USB: noin 3 s kuluttua tulee ilmoitus. Kytke takaisin: teksti jatkuu noin 5–10 s:ssa |
| 40 | GridTracker (0.13.0) | Tallenna QSO ilman lokaattoria: asema ilmestyy GridTracker2:n kartalle, ja tilarivillä lukee *sent (… from QRZ.com)* |

Ongelmatilanteissa ohjelman loki on `%APPDATA%\CWStation\cwstation.log`.

## Tiedossa olevat rajoitukset (0.13.0)

- **Kaista:** tulkki käsittelee koko 400–1200 Hz:n kaistan. Useampi signaali samassa kaistassa sotkee tulkinnan, joten käytä kapeaa CW-suodinta. Ohjelma erottaa asemat toisistaan sävelkorkeuden perusteella (0.4.0), mutta ei vielä suodata pois muita kuin valittua signaalia (FR-RX-07), eikä erottelu toimi, jos asemat lähettävät yhtä aikaa tai lähes samalla taajuudella (alle 30 Hz ero).
- **Oma sivuääni:** oma sivuääni näkyy `ref`-rivinä. Ohjelma ei vielä vertaa sitä lähetettyyn tekstiin eikä varoita eroista (UC13, P2). Jos radio ei vie sivuääntä kuulokelähtöön, ref-riviä ei tule.
- **Taajuus:** ilman CAT-yhteyttä (rigctld tai Flrig) taajuus kirjoitetaan työkalurivin kenttään käsin, ja bändi päätellään siitä.
- **Contest-exchange:** vastaanotettu exchange poimitaan tulkitusta tekstistä, joten tulkintavirhe voi antaa väärän numeron. Enter tallentaa QSO:n heti TU:n jälkeen, joten tarkista *Exch*-kenttä ennen Enteriä. Contest-moodia ei ole vielä kokeiltu oikeassa kilpailussa.
- **Flrig:** testattu vain simulaattoria vastaan, ei vielä oikealla Flrigillä ja radiolla.
- **CAT:** *Narrow* ja kaistanleveyden lukema riippuvat radion Hamlib-ajurista. Kaikki ajurit eivät osaa asettaa kaistanleveyttä, jolloin tilarivi kertoo radion hylänneen komennon.
- **Kenttien poiminta:** poiminta perustuu tavallisiin CW-lyhenteisiin (`RST`, `UR`, `NAME`, `OP`, `QTH`). Tulkintavirhe tai poikkeava sanajärjestys jää huomaamatta, joten tarkista kentät ennen tallennusta.
- **Nopeusarvio:** lasketaan tulkituista merkeistä, joten se vaatii vähintään viisi merkkiä ja olettaa tasaisen konelähetyksen. Käsiavaimella nopeus heittelee, ja alle 15 WPM:n lähetyksissä arvio on muutaman prosentin matala.
- **Δ Hz:** vaatii, että radion sivuääni kuuluu äänikortille. Ilman sitä ohjelma ei tiedä omaa lähetystaajuuttaan eikä näytä eroa.
- **WinKeyer:** ei heartbeatia (ks. yllä), eivätkä ohjelman aikarajat (SR-02, SR-03) päde. Laitetta ei ole testattu oikealla raudalla, vain protokollasimulaattorilla; ensimmäisen kokeilijan kannattaa käydä läpi käyttöönottotestin kohdat 23–26. Melalla lähettäminen kesken ohjelman lähetyksen (paddle break-in) tyhjentää laitteen puskurin, mistä ohjelma kertoo vain lokissa.
- **RST-ehdotus:** perustuu vastaanotetun äänen signaali-kohinasuhteeseen, ei radion S-mittariin. Kapea suodin, QSB ja kohinasalpa muuttavat lukemaa, joten pidä sitä lähtökohtana eikä mittaustuloksena. Luettavuus R arvioidaan samasta luvusta, ei tulkinnan virheistä.
- **Wavelog:** vain QSO:n lähetys. Ohjelma ei lue lokia Wavelogista. *Worked before* -tieto tulee omasta ADIF-tiedostosta ja valinnaisesta toisesta ADIF-tiedostosta, joten Wavelogin vienti pitää päivittää käsin.
- **GridTracker:** testattu vain paikallista UDP-vastaanotinta vastaan, ei vielä oikealla GridTracker2:lla. Vain lokitetut QSO:t lähetetään, ei kuultuja asemia.
- **TUNE WinKeyerillä:** ei laitteen omaa aikarajaa (ks. yllä).
- **Laitteistoinen aikaraja:** keyerin laitteistoinen aikarajapiiri puuttuu vielä. Jumittuneen ESP:n varmistuksena on vain sen oma watchdog.

## Kehittäjälle

```
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m cwstation --sim-keyer --wav oma_aanite.wav  # ilman radiota ja keyeriä
python -m pytest -q tests
python -m cwstation.tx.keyer_sim --port 8181          # erillinen keyer-simulaattori
```

- `--sim-keyer` käyttää sisäänrakennettua keyer-simulaattoria ja simuloitua radioääntä (kohina ja sivuääni 600 Hz). Mitään ei avainneta, ja ikkunassa näkyy keltainen varoituspalkki.
- `--wav` käyttää tiedostoa äänikortin sijaan (toistetaan silmukkana reaaliajassa). Yhdessä `--sim-keyer`in kanssa tiedosto sekoitetaan simuloituun sivuääneen, joten sillä voi harjoitella QSO:ta.
- `--selftest 15` ajaa automaattisen savutestin.
