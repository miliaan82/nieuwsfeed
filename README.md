# Persoonlijke AI-nieuwsfeed

Deze repository combineert geselecteerde nieuwsbronnen tot één persoonlijke RSS-feed. De pipeline
verwijdert eerst exacte dubbelen, maakt daarna lokaal goedkope kandidaatclusters
en stuurt uitsluitend die clusters naar Gemini. Artikelen over dezelfde gebeurtenis
blijven staan wanneer ze aantoonbaar extra informatiewaarde hebben.

De gepubliceerde feed komt na het activeren van GitHub Pages beschikbaar op:

`https://miliaan82.github.io/nieuwsfeed/feed.xml`

## Werking

1. GitHub Actions start elke 30 minuten.
2. `newsfeed.py` haalt RSS-feeds, openbare nieuwsbriefarchiefmetadata en de
   officiële NOS Teletekst-nieuwsindex op.
3. Sport- en gossipartikelen worden verwijderd op basis van de RSS-categorie en
   het URL-pad; voor sport geldt daarnaast een beperkte titelcontrole. De regels
   staan in `config/sources.json`.
4. De aggregator voegt nieuwe items samen met 72 uur historie uit een private
   GitHub Actions-cache. Langzamere nieuwsbriefbronnen kunnen een eigen, ruimer
   venster krijgen zodat de nieuwste editie zichtbaar blijft.
5. Exact gelijke URL's (zonder trackingparameters) en exact gelijke RSS-inhoud
   worden lokaal verwijderd.
6. Alleen wanneer een RSS-samenvatting ontbreekt of erg kort is, leest de bot een
   begrensd deel van de publieke artikelpagina om uitsluitend de OpenGraph- of
   meta-description op te halen. De artikeltekst wordt niet verwerkt.
7. Embeddings en lokale woordoverlap selecteren kandidaatclusters. Tussen
   DPG-kranten ligt de kandidaatdrempel lager; dat is geen verwijderregel.
   Teletekst-koppen staan los van de clustering en gaan niet naar Google.
8. Eén begrensd Flash-verzoek per run (maximaal vier clusters en twaalf artikelen)
   vraagt om JSON-beslissingen op basis van openbare metadata, zonder gegenereerde
   tekst. Met de bestaande cache wordt ongewijzigde inhoud niet opnieuw voor
   dezelfde stap aangeboden. Een 429 pauzeert de getroffen stap zes uur; bij
   een embeddingfout worden geen nieuwe Flash-beslissingen gevraagd.
9. De workflow publiceert `public/feed.xml`, `public/index.html` en
   `public/status.json` rechtstreeks via GitHub Pages.

Exacte en bevestigde DPG-dubbelen krijgen één voorkeurslink en vermelden de
andere kranten in de beschrijving. Dezelfde gebeurtenis is niet genoeg om iets
weg te laten: nieuwe feiten, expertise en andere invalshoeken blijven staan.
Een gecachte beslissing vervalt als de vergelijking wijzigt of de voorkeurslink
niet meer beschikbaar is in de historie.

### Fail-safe

Als de API-sleutel ontbreekt, Gemini niet bereikbaar is, het gratis quotum op is
of de respons ongeldig is, wordt geen nieuw mogelijk inhoudelijk duplicaat
verwijderd. Alleen exacte deduplicatie en eerder geldig gecachete beslissingen
blijven actief. Een bronstoring blokkeert de overige bronnen niet; nog geldige items
uit de vorige feed blijven binnen hun bronvenster beschikbaar.

## Eenmalige configuratie op GitHub

1. Maak in Google AI Studio een apart Google-project zonder gekoppelde
   betaalmethode. Activeer geen betaalde tier.
2. Open **Settings → Secrets and variables → Actions → New repository secret**.
3. Maak het secret `GEMINI_API_KEY` met de sleutel uit dat gratis project.
4. Open **Settings → Pages** en kies bij **Source** voor **GitHub Actions**.
5. Open **Actions → Update news feed → Run workflow** voor de eerste handmatige run.
6. Voeg daarna de bovenstaande `feed.xml`-URL toe aan je RSS-reader.

Het standaardmodel is `gemini-3.8-flash`. Een ander model kan zonder codewijziging
worden ingesteld als Actions-variable `GEMINI_MODEL`.

De feed wordt om minuut 7 en 37 van ieder uur opnieuw gebouwd. Een RSS-reader
bepaalt zelf wanneer hij de feed opnieuw ophaalt; daardoor kan een nieuw artikel
daar later verschijnen dan op de statuspagina. De feed bevat een TTL-hint van
30 minuten.

## Lokale uitvoering

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python newsfeed.py
python -m unittest discover -s tests -v
```

Zonder `GEMINI_API_KEY` draait de lokale versie bewust met Jaccard-voorselectie en
exact-only-verwijdering. Voor
een volledige lokale run:

```bash
GEMINI_API_KEY="..." GEMINI_MODEL="gemini-3.8-flash" python newsfeed.py
```

## Configuratie

Bronnen en standaardvensters staan in `config/sources.json`. Waar mogelijk is één
brede krantfeed gebruikt om doublures tussen homepage- en rubriekfeeds te vermijden.

Ondersteunde environment variables:

| Variabele | Standaard | Betekenis |
|---|---:|---|
| `GEMINI_API_KEY` | leeg | Activeert semantische beoordeling |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini-model-ID |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-2` | Model voor kandidaatclustering |
| `EMBEDDING_DIMENSIONS` | `768` | Aantal dimensies per embedding |
| `EMBEDDING_SIMILARITY_THRESHOLD` | `0.85` | Cosine-grens voor kandidaatclusters |
| `DPG_EMBEDDING_SIMILARITY_THRESHOLD` | `0.78` | Lagere kandidaatgrens tussen DPG-titels |
| `EMBEDDING_BATCH_SIZE` | `20` | Artikelen per embedding-request |
| `EMBEDDING_MAX_NEW_PER_RUN` | `15` | Maximum nieuwe embeddings per run |
| `METADATA_MINIMUM_CHARS` | `80` | RSS-samenvattingen hieronder mogen worden verrijkt |
| `METADATA_MAX_PAGES_PER_RUN` | `30` | Maximum artikelpagina's voor metadata per run |
| `HISTORY_HOURS` | `72` | Maximale ouderdom van artikelen |
| `CLUSTER_WINDOW_HOURS` | `36` | Tijdvenster voor kandidaatvergelijking |
| `PUBLIC_BASE_URL` | GitHub Pages-URL | Basis-URL in de RSS-feed |
| `LOG_LEVEL` | `INFO` | Python-logniveau |

## Uitvoer en privacy

- `public/feed.xml`: de RSS-feed.
- `public/index.html`: leesbare statuspagina.
- `public/status.json`: machineleesbare bron- en runstatus.
- `.cache/newsfeed`: private, kortlevende Actions-cache voor historie,
  paginametadata, gekwantiseerde embeddings en alleen hashes/ID's van
  Gemini-beoordelingen; deze map wordt niet gepubliceerd of gecommit.

De software haalt geen volledige (betaalde) artikelen op en stuurt die dus ook
niet naar Gemini. Metadata-ophaling accepteert alleen HTTPS, vooraf toegestane
brondomeinen en publieke IP-adressen, volgt maximaal drie gecontroleerde redirects
en leest maximaal 128 KiB. De workflow heeft alleen leesrecht op de repository;
publicatie verloopt via het afzonderlijke Pages-permission. Externe Actions zijn
op volledige commit-SHA's vastgezet, Python-afhankelijkheden staan met hashes in
`requirements.lock`, en CodeQL en Dependabot controleren nieuwe wijzigingen.

Het repositorysecret wordt alleen als HTTP-header aan Google aangeboden. De
publieke feed en status bevatten geen API-sleutel, persoonlijke leesgeschiedenis
of klikgedrag. Ze bevatten wel bewust openbare nieuwsmetadata en de GitHub-
gebruikersnaam die al in de openbare Pages-URL staat.

Voor NOS Teletekst worden alleen koppen en paginalinks uit pagina's 101–103
verwerkt. Sportpagina's en de tekst van de detailpagina's worden niet opgehaald;
Teletekst-items krijgen daardoor geen inhoudelijke Flash-beoordeling.

AI Report en Turing Station (nieuwsbrieven en gidsen) verschijnen als korte
leesmeldingen met een link naar de uitgever. Alleen de openbare indexen worden
opgehaald. Er wordt geen nieuwsbrieftekst gepubliceerd of naar Gemini gestuurd.

Bij een nieuw gratis project kan de embeddingcache zich over meerdere runs vullen
door `EMBEDDING_MAX_NEW_PER_RUN`. Een HTTP 429 betekent dat het gratis quotum of
de tijdelijke snelheidslimiet is bereikt; de run blijft dan veilig werken met de
reeds beschikbare embeddings en lokale tekstvergelijking.

## Proef met Decision 2

Start **Actions → Update news feed → Run workflow** op de proefbranch,
of vanaf `main` met `decision_trial`.
De proef publiceert niet naar Pages en gebruikt een aparte cache. Open het
artefact `decision-preview` voor de RSS en de aantallen in `status.json`.
Zonder bevestiging draait de proef zonder model. Controleer eerst dat de sleutel
bij een gratis Google-project zonder actieve facturering hoort en zet dan
de repositoryvariabele `DECISION_FREE_PROJECT_CONFIRMED` op `true`.
De reguliere publicatie gebruikt dezelfde Decision-route zonder Flash of Google-embeddings.
Tot het gratis project is bevestigd, publiceert hij de RSS met lokale bundeling en broncontext.
De tussentijdse kwartierverversing doet geen nieuwe modelaanvragen.
Controleer na inschakelen `gemini.successful_requests` in `status.json`.

Voor een lokale proef kun je `DECISION_PROFILE_FILE` naar een privébestand
laten wijzen, bijvoorbeeld de JSON-export van de reader. Zet het profiel niet in
de repository. Drie netto stemmen op verschillende berichten geven een rubriek
meer of minder gewicht; expliciete gewichten gaan voor. Alleen passende signalen
gaan mee naar Decision. De export en leesgeschiedenis worden niet doorgestuurd.
