# CW Keyer

Tietokoneohjelma, joka tulkitsee radiosta kuuluvan sähkötyksen tekstiksi ja lähettää kirjoittamasi tekstin takaisin CW:nä, eli CW-yhteydet onnistuvat ilman omaa sähkötystaitoa.

![CW Station 0.5.0](docs/screenshot-0.5.0.png)

Radion avainnus hoituu mikrokontrollerilla (Wemos D1 mini, ESP8266), joka sulkee WiFi-käskystä radion avainlinjan kytkimellä: kokeiluun riittää tavallinen mekaaninen relekortti, mutta pysyvään asennukseen kannattaa vaihtaa reed-rele tai PhotoMOS-rele, esim. PVT412 (400 V, napaisuudeton, ei kulu – kestää myös putkiradion negatiivisen hilajännitteen).

```
radio --ääni--> PC (CW Station) --WiFi--> Wemos D1 mini --D1--> rele --> radion KEY-jakki
                                                                          tip = avain
                                                                          sleeve = maa
```

![Avainnusrajapinnan proto: Wemos D1 mini, relekortti ja 3,5 mm:n jakkijohto](hardware/interface-proto.jpg)

Koko rautaosa on tässä: mikrokontrollerikortti, relekortti ja jakkijohto, osia kymmenisellä eurolla, ei piirilevyä eikä koteloa. Se riittää, koska äly asuu ohjelmassa — ajoitus, tulkinta, makrot ja loki hoidetaan PC:llä, ja raudan ainoa tehtävä on sulkea avainlinja käskystä ja päästää irti heti, jos ohjaus katkeaa. Kytkentä ja testit: [`hardware/`](hardware/).

| Kansio | Sisältö |
| --- | --- |
| [`hardware/`](hardware/) | Kytkentä, osaluettelo ja laitteistotestit |
| [`firmware/cwkeyer-esp8266/`](firmware/cwkeyer-esp8266/) | Keyerin firmware, kytkentäohje ja WebSocket-protokolla |
| [`firmware/cwkeyer-esp8266-human/`](firmware/cwkeyer-esp8266-human/) | Vaihtoehtoinen firmware: ihmismäinen käsiala, säädöt keyerin omalla verkkosivulla |
| [`cwstation/`](cwstation/) | Ohjelma (Python + PySide6) – käyttöohje ja asennus: [`docs/cwstation.md`](docs/cwstation.md) |

**Ohjelma on vielä testiversio (0.x)**, mutta sillä on tehty oikeita QSO:ita. Valmiit Windows- ja Linux-paketit: [Releases](https://github.com/gisestek/CW-keyer/releases).

Ohjelmaa voi kokeilla myös ilman tämän projektin keyeriä: se osaa puhua **WinKeyer**-laitteille sarjaportin yli (K1EL WinKeyer ja yhteensopivat, esim. K3NG). Huomaa, ettei WinKeyerissä ole heartbeatia, joten ohjelman kaatuessa laite lähettää puskurinsa loppuun — oma keyer pysäyttää lähetyksen 3 sekunnissa.

## Ominaisuudet

- Sähkötyksen tulkinta tekstiksi reaaliajassa, myös heikoista signaaleista
- Lyhenteiden selitykset suoraan tekstissä: `QSB (signal fading) PLS (please) QRS (send slower)` – saa pois asetuksista
- Vesiputousnäyttö ja samassa suotimessa kuuluvien asemien erottelu väreittäin
- Vastaaseman nopeuden, taajuuseron ja signaalin mittaus sekä RST-ehdotus
- Lähetys kirjoittamalla tai muokattavilla makroilla, CQ-toisto, TUNE ja aina näkyvä STOP
- QSO-kenttien poiminta tekstistä, ADIF-loki ja lähetys Wavelogiin ja GridTracker2:een
- Tunnuspaneeli: QRZ.com-tiedot ja aiemmat yhteydet asemaan
- Contest-moodi: Run ja S&P, juokseva numero, dupe-tarkistus ja oma loki
- Radion ohjaus (CAT) Hamlibin `rigctld`:n tai Flrigin kautta: taajuus, nollalyönti ja kapea suodin
- Oma WiFi-keyer tai WinKeyer-yhteensopiva laite
- Ilmoitus uusista versioista, Windowsissa päivitys yhdellä klikkauksella

## Lisenssi

AGPL-3.0-or-later. Sähkötyksen tulkinta perustuu [DeepCW](https://github.com/e04/deepcw-engine)-malliin (MIT).
