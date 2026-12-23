# Cobbleverse szerver – Linux

Ez a projekt a Modrinth legfrissebb stabil COBBLEVERSE kiadásából készít natív
Fabric szervert. Jelenleg Minecraft **1.21.1**-et támogat. A telepítő a
Modrinth indexben felsorolt összes fájlt ellenőrzi és letölti, a
szerverfájlokat pedig a `server/` könyvtárba telepíti vagy frissíti.

## Mire számíts a megadott gépen?

A modpack készítője legalább **6 GB szerver-RAM-ot** ajánl. A 4 GB-os gép a
megadott célhoz szűkös, a kétmagos CPU pedig a modolt világ-generálásnál és
csúcsidőben lehet szűk keresztmetszet. Az alábbi beállítások mérséklik a
terhelést, de az öt egyidejű játékos melletti akadásmentesség nem garantálható.
Ha a 4 GB a teljes gép memóriája, ne adj több memóriát a JVM-nek: az operációs
rendszernek és a natív memóriahasználatnak is kell tartalék.

## Telepítés

Szükséges: 64 bites **x86_64 Linux**, `curl`, `tar` és `sha256sum`. A telepítő
a Python 3.12-t és a Java 21 futtatókörnyezetet is a projekt `.runtime/`
könyvtárába tölti le, rendszerszintű telepítés nélkül. Az első futás több száz
MB adatot tölthet le.

```bash
chmod +x install.sh start.sh
./install.sh
```

Első telepítés után olvasd el a [Minecraft EULA-t](https://aka.ms/MinecraftEULA),
és fogadd el, ha egyetértesz vele: a `server/eula.txt` fájlban állítsd
`eula=false` értékét `eula=true`-ra. Ezután:

```bash
./start.sh
```

A szerver `whitelist`-tel indul. A szerver konzoljában vedd fel a játékosokat:

```text
whitelist add JatekosNeve
```

Minden játékos ugyanazt a Modrinth COBBLEVERSE kiadást használja, mint amit a
szerverre telepítettél.

Engedélyezd a **TCP 25565** portot a tűzfalon és – ha az internet felől
csatlakoznak – a routeren is. Ne kapcsold ki az `online-mode` beállítást.

## Teljesítmény és biztonságos frissítés

- A JVM maximum **2500 MB** heapet kap, `G1GC`-vel; a fennmaradó memória az
  operációs rendszernek és a JVM natív részeinek marad.
- A portable Python és Java a `.runtime/` alatt marad, nem módosítja a rendszer
  PATH-ját, és a telepített projektkönyvtárral együtt áthelyezhető egy
  kompatibilis x86_64 Linux gépre. Az adott Linux rendszeren szükséges natív
  rendszerkönyvtárak továbbra is elérhetők kell legyenek.
- A Python a Python Build Standalone csomagjából, a Java az Eclipse Temurin
  kiadásából származik; a telepítő mindkét letöltés ellenőrzőösszegét ellenőrzi.
- A szerver legfeljebb **5 játékost**, **6 chunk látótávolságot** és **4 chunk
  szimulációs távolságot** engedélyez. A repülés modolt Pokémonok miatt engedélyezett.
- A modpackba épített szerveroldali teljesítménymodok és konfigurációk
  megmaradnak. A telepítő nem ad hozzá a modpack indexében nem szereplő
  fájlokat; a kliensoldali modok is letöltődnek, a Fabric Loader a környezet
  alapján kihagyhatja őket a szerver betöltésekor.
- A telepítő a modpack Minecraft-verziójához tartozó legújabb stabil Fabric
  Loadert használja, nem az indexben rögzített Loadert; a Fabric installerből
  szintén a legújabb stabil kiadást tölti le.
- Az `./install.sh` minden futtatáskor ellenőrzi a legfrissebb stabil
  Cobbleverse kiadást és a Fabric Loadert. Ha valamelyik változott, friss
  szerverfájlokat készít, miközben megőrzi a világot,
  `server.properties`-t, EULA-t, whitelistet, admin- és tiltólistákat, valamint
  a `config/` és `datapacks/` tartalmát. A modpack konfigurációi közül az
  azonos nevű meglévő fájlok megmaradnak.
- Frissítés előtt állítsd le a szervert, és készíts külön mentést. Sikeres
  frissítéskor a régi teljes telepítés `server.backup-<időbélyeg>` néven
  megmarad a visszaállításhoz, ezért legyen elég szabad lemezterület az új
  fájlok és a megőrzött világ másolatának. A telepítő csak a saját
  verziójelölőjével rendelkező `server/` könyvtárat frissíti. Ha a legújabb release már nem
  Minecraft 1.21.1-es, a frissítés hibával leáll, a meglévő szerver érintetlen
  marad.

Ha a világban új chunkok generálása közben jelentkezik lag, előre generáld le a
játékterületet egy külön karbantartási ablakban, vagy csökkentsd a
`view-distance` értékét 5-re. A swap nem helyettesíti a RAM-ot, és aktív
használata növelheti az akadozást. Hosszabb, stabil 5 fős játékhoz a legnagyobb
előrelépést legalább 6 GB RAM és erősebb, jó egyszálas teljesítményű CPU adja.
