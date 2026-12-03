# Elpriser DK1

Daglige data fra Energi Data Service for DK1, hentet af en Raspberry Pi og brugt i dashboardet "Brændselspriser og elkedel".

| Fil | Indhold | Opløsning |
|---|---|---|
| `data/ÅÅÅÅ-MM/spot.csv` | Spotpriser (DayAheadPrices) i DKK og EUR | Kvarter |
| `data/ÅÅÅÅ-MM/kapacitet.csv` | aFRR-kapacitet: købt MW og pris op/ned | Time |
| `data/ÅÅÅÅ-MM/aktivering.csv` | aFRR-aktivering kogt ned fra sekunddata: gns. MW op/ned og gns. pris op/ned (EUR/MWh) | Kvarter |

Alle tidspunkter i kolonnen `TimeUTC` er i UTC. Månedsmappen følger også UTC.

---

## Opsætning, trin for trin

### 1. Opret repository'et på GitHub

1. Log ind på github.com, og klik på **+** øverst til højre → **New repository**.
2. Navn: `elpriser-dk1`.
3. Vælg **Public**.
4. Sæt flueben i **Add a README file**.
5. Klik **Create repository**.

### 2. Læg scriptet ind

1. I det nye repository: klik **Add file** → **Upload files**.
2. Træk `hent_eds.py` (og evt. denne `README.md`) ind, og klik **Commit changes**.

### 3. Lav en adgangsnøgle til Pi'en

Pi'en skal have lov til at skubbe filer op. Har du allerede en nøgle fra Nordnet-projektet, kan du bruge den, hvis den gælder for alle dine repositories. Ellers laver du en ny:

1. Klik på dit profilbillede → **Settings** → **Developer settings** (nederst i venstre side) → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Navn: `pi-elpriser`. Udløb: fx 1 år.
3. **Repository access**: *Only select repositories* → vælg `elpriser-dk1`.
4. **Permissions** → **Repository permissions** → **Contents**: *Read and write*.
5. Klik **Generate token**, og kopiér nøglen. Den vises kun én gang.

### 4. Hent repository'et ned på Pi'en

Åbn en terminal på Pi'en (fx via Raspberry Pi Connect) og skriv. Ret `DITBRUGERNAVN`, navnet og mailen:

```bash
cd ~
git clone https://github.com/DITBRUGERNAVN/elpriser-dk1.git
cd elpriser-dk1
git config user.name "Raspberry Pi"
git config user.email "din@mail.dk"
git config credential.helper store
```

`credential.helper store` betyder, at Pi'en husker nøglen efter første gang.

### 5. Test uden at skubbe

```bash
python3 hent_eds.py --dage 1 --ingen-push
ls data/*
```

Der skulle nu ligge en månedsmappe med `spot.csv`, `kapacitet.csv` og `aktivering.csv`.

### 6. Første rigtige kørsel

```bash
python3 hent_eds.py --dage 1
```

Git spørger om brugernavn og adgangskode. Skriv dit GitHub-brugernavn, og indsæt **nøglen fra trin 3 som adgangskode**. Tjek bagefter på github.com, at mappen `data` er dukket op.

### 7. Hent historikken (kun én gang)

```bash
python3 hent_eds.py --fra 2026-01-01 --til 2026-12-03
```

Det tager et stykke tid, fordi aktiveringerne er store at hente: regn med en time eller to. Pi'en henter ét døgn ad gangen og smider sekunddataene væk, når de er kogt ned.

### 8. Kør automatisk hver morgen

```bash
crontab -e
```

Vælg evt. `nano` som editor, og tilføj nederst:

```
37 6 * * * cd $HOME/elpriser-dk1 && /usr/bin/python3 hent_eds.py >> $HOME/elpriser-dk1.log 2>&1
```

Gem med **Ctrl+O**, **Enter**, og luk med **Ctrl+X**. Nu kører scriptet kl. 6:37 hver morgen. Det henter de seneste 3 døgn, så rettede tal og døgn, der fejlede, bliver hentet igen. Loggen ligger i `~/elpriser-dk1.log`.

---

## Fejlfinding

| Problem | Løsning |
|---|---|
| `git push fejlede` | Nøglen er udløbet eller har ikke *Contents: Read and write*. Lav en ny, og kør `git push` én gang i hånden for at gemme den. |
| Et døgn mangler | Kør `python3 hent_eds.py --fra ÅÅÅÅ-MM-DD --til ÅÅÅÅ-MM-DD` for perioden. |
| Hvad skete der i nat? | `tail -50 ~/elpriser-dk1.log` |
