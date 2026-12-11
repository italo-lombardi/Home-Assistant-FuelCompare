/**
 * Fuel Compare Card
 * Custom Lovelace card for the Home Assistant Fuel Compare integration.
 * Renders one configured fuel station (an HA device) as a fancy price board:
 * brand header, open/closed pill, and a tile per fuel with price, currency,
 * price-movement arrow (up/down/flat) and a stale badge.
 *
 * No build step: this is the final artifact, served by the integration from
 * custom_components/fuelcompare_ie/frontend/ and auto-registered as a Lovelace
 * resource. Bump CARD_VERSION only when the card itself changes.
 */

const CARD_VERSION = "0.8.1";

console.info(
  `%c FUELCOMPARE-CARD %c v${CARD_VERSION} `,
  "color: white; background: #2e7d32; font-weight: bold; padding: 2px 6px; border-radius: 3px 0 0 3px;",
  "color: #2e7d32; background: #e8f5e9; font-weight: bold; padding: 2px 6px; border-radius: 0 3px 3px 0;"
);

// Canonical no-build LitElement bootstrap — LitElement is reachable from an
// element HA always defines before custom card JS runs.
const LitElement = Object.getPrototypeOf(
  customElements.get("home-assistant-main") || customElements.get("hui-view")
);
const html = LitElement.prototype.html;
const css = LitElement.prototype.css;

// fuel key → { icon, label }. Mirrors _PRICE_SENSOR_REGISTRY in sensor.py.
const FUELS = {
  unleaded: { icon: "mdi:gas-station", label: "Unleaded" },
  petrol: { icon: "mdi:gas-station", label: "Petrol" },
  diesel: { icon: "mdi:gas-station-outline", label: "Diesel" },
  kerosene: { icon: "mdi:fire", label: "Kerosene" },
  cng: { icon: "mdi:gas-cylinder", label: "CNG" },
  lpg: { icon: "mdi:propane-tank", label: "LPG" },
  e10: { icon: "mdi:leaf", label: "E10" },
  e85: { icon: "mdi:leaf", label: "E85" },
  premium_unleaded: { icon: "mdi:gas-station", label: "Premium Unleaded" },
  premium_unleaded_98: { icon: "mdi:gas-station", label: "Premium Unleaded 98" },
  premium_diesel: { icon: "mdi:gas-station-outline", label: "Premium Diesel" },
  unleaded_servito: { icon: "mdi:gas-station", label: "Unleaded (Servito)" },
  diesel_servito: { icon: "mdi:gas-station-outline", label: "Diesel (Servito)" },
  adblue: { icon: "mdi:water", label: "AdBlue" },
};
const FUEL_KEYS = Object.keys(FUELS);
const DOMAIN = "fuelcompare_ie";

// Card-only UI text per language (native-speaker translated). Keys never change.
const CARD_STRINGS = {
  "en": {
    "open": "Open",
    "closed": "Closed",
    "no_prices": "No fuel prices available yet.",
    "more_info": "More info",
    "hide_details": "Hide details",
    "show_details": "Show details",
    "stale": "stale",
    "stale_title": "Price may be stale",
    "history_head": "Price history ({days}d)",
    "history_empty": "No history yet — it builds as Home Assistant records prices over time.",
    "select_station": "Select a Fuel Compare station in the card editor.",
    "invalid_config": "Invalid configuration",
    "ed_device": "Station",
    "ed_title": "Title (optional)",
    "ed_show_movement": "Show price movement",
    "ed_show_history": "Show price history",
    "ed_show_status": "Show open/closed",
    "ed_details_expanded": "Expand details by default",
    "ed_note": "Some options depend on data the station's provider supplies (for example price movement and history need price sensors, open/closed needs opening hours), so they may have no effect for every provider."
  },
  "bg": {
    "open": "Отворено",
    "closed": "Затворено",
    "no_prices": "Все още няма налични цени на горивата.",
    "more_info": "Още информация",
    "hide_details": "Скрий подробностите",
    "show_details": "Покажи подробности",
    "stale": "остаряла",
    "stale_title": "Цената може да е остаряла",
    "history_head": "История на цените ({days} д.)",
    "history_empty": "Все още няма история — тя се натрупва, докато Home Assistant записва цените с течение на времето.",
    "select_station": "Изберете станция на Fuel Compare в редактора на картата.",
    "invalid_config": "Невалидна конфигурация",
    "ed_device": "Станция",
    "ed_title": "Заглавие (по избор)",
    "ed_show_movement": "Показване на промяната в цената",
    "ed_show_history": "Показване на историята на цените",
    "ed_show_status": "Показване на отворено/затворено",
    "ed_details_expanded": "Разгъване на подробностите по подразбиране",
    "ed_note": "Някои опции зависят от данните, които предоставя доставчикът на станцията (например промяната и историята на цените изискват сензори за цени, а отворено/затворено изисква работно време), така че може да не действат при всички доставчици."
  },
  "bs": {
    "open": "Otvoreno",
    "closed": "Zatvoreno",
    "no_prices": "Cijene goriva još nisu dostupne.",
    "more_info": "Više informacija",
    "hide_details": "Sakrij detalje",
    "show_details": "Prikaži detalje",
    "stale": "zastarjelo",
    "stale_title": "Cijena je možda zastarjela",
    "history_head": "Historija cijena ({days} d)",
    "history_empty": "Još nema historije — nastaje kako Home Assistant s vremenom bilježi cijene.",
    "select_station": "Odaberite Fuel Compare stanicu u uređivaču kartice.",
    "invalid_config": "Neispravna konfiguracija",
    "ed_device": "Stanica",
    "ed_title": "Naslov (opcionalno)",
    "ed_show_movement": "Prikaži kretanje cijene",
    "ed_show_history": "Prikaži historiju cijena",
    "ed_show_status": "Prikaži otvoreno/zatvoreno",
    "ed_details_expanded": "Podrazumijevano proširi detalje",
    "ed_note": "Neke opcije zavise od podataka koje isporučuje provajder stanice (npr. kretanje i historija cijena zahtijevaju senzore cijena, a otvoreno/zatvoreno zahtijeva radno vrijeme), pa možda neće imati učinka kod svakog provajdera."
  },
  "ca": {
    "open": "Obert",
    "closed": "Tancat",
    "no_prices": "Encara no hi ha preus de combustible disponibles.",
    "more_info": "Més informació",
    "hide_details": "Amaga els detalls",
    "show_details": "Mostra els detalls",
    "stale": "desactualitzat",
    "stale_title": "El preu pot estar desactualitzat",
    "history_head": "Historial de preus ({days} d)",
    "history_empty": "Encara no hi ha historial: es crea a mesura que Home Assistant registra els preus.",
    "select_station": "Selecciona una estació de Fuel Compare a l'editor de la targeta.",
    "invalid_config": "Configuració no vàlida",
    "ed_device": "Estació",
    "ed_title": "Títol (opcional)",
    "ed_show_movement": "Mostra la variació del preu",
    "ed_show_history": "Mostra l'historial de preus",
    "ed_show_status": "Mostra obert/tancat",
    "ed_details_expanded": "Desplega els detalls per defecte",
    "ed_note": "Algunes opcions depenen de les dades que ofereix el proveïdor de l'estació (per exemple, la variació i l'historial de preus necessiten sensors de preu, i obert/tancat necessita l'horari d'obertura), de manera que pot ser que no tinguin efecte amb tots els proveïdors."
  },
  "cs": {
    "open": "Otevřeno",
    "closed": "Zavřeno",
    "no_prices": "Zatím nejsou k dispozici žádné ceny paliv.",
    "more_info": "Více informací",
    "hide_details": "Skrýt podrobnosti",
    "show_details": "Zobrazit podrobnosti",
    "stale": "zastaralé",
    "stale_title": "Cena může být zastaralá",
    "history_head": "Historie cen ({days} d)",
    "history_empty": "Zatím žádná historie – vytváří se postupně, jak Home Assistant zaznamenává ceny.",
    "select_station": "V editoru karty vyberte stanici Fuel Compare.",
    "invalid_config": "Neplatná konfigurace",
    "ed_device": "Stanice",
    "ed_title": "Název (volitelné)",
    "ed_show_movement": "Zobrazit vývoj ceny",
    "ed_show_history": "Zobrazit historii cen",
    "ed_show_status": "Zobrazit otevřeno/zavřeno",
    "ed_details_expanded": "Ve výchozím stavu rozbalit podrobnosti",
    "ed_note": "Některé možnosti závisí na datech, která dodává poskytovatel stanice (například vývoj ceny a historie vyžadují cenové senzory, otevřeno/zavřeno vyžaduje otevírací dobu), proto nemusí fungovat u všech poskytovatelů."
  },
  "cy": {
    "open": "Ar Agor",
    "closed": "Ar Gau",
    "no_prices": "Dim prisiau tanwydd ar gael eto.",
    "more_info": "Mwy o wybodaeth",
    "hide_details": "Cuddio manylion",
    "show_details": "Dangos manylion",
    "stale": "hen",
    "stale_title": "Gall y pris fod yn hen",
    "history_head": "Hanes prisiau ({days} diwrnod)",
    "history_empty": "Dim hanes eto — mae'n cronni wrth i Home Assistant gofnodi prisiau dros amser.",
    "select_station": "Dewiswch orsaf Fuel Compare yng ngolygydd y cerdyn.",
    "invalid_config": "Ffurfweddiad annilys",
    "ed_device": "Gorsaf",
    "ed_title": "Teitl (dewisol)",
    "ed_show_movement": "Dangos symudiad prisiau",
    "ed_show_history": "Dangos hanes prisiau",
    "ed_show_status": "Dangos ar agor/ar gau",
    "ed_details_expanded": "Ehangu manylion yn ddiofyn",
    "ed_note": "Mae rhai opsiynau'n dibynnu ar ddata a ddarperir gan ddarparwr yr orsaf (er enghraifft, mae angen synwyryddion prisiau ar gyfer symudiad a hanes prisiau, ac mae angen oriau agor ar gyfer y statws ar agor/ar gau), felly efallai na fyddant yn cael effaith gyda phob darparwr."
  },
  "da": {
    "open": "Åben",
    "closed": "Lukket",
    "no_prices": "Ingen brændstofpriser tilgængelige endnu.",
    "more_info": "Mere info",
    "hide_details": "Skjul detaljer",
    "show_details": "Vis detaljer",
    "stale": "forældet",
    "stale_title": "Prisen kan være forældet",
    "history_head": "Prishistorik ({days} d.)",
    "history_empty": "Ingen historik endnu – den opbygges, efterhånden som Home Assistant registrerer priser over tid.",
    "select_station": "Vælg en Fuel Compare-station i korteditoren.",
    "invalid_config": "Ugyldig konfiguration",
    "ed_device": "Station",
    "ed_title": "Titel (valgfri)",
    "ed_show_movement": "Vis prisudvikling",
    "ed_show_history": "Vis prishistorik",
    "ed_show_status": "Vis åben/lukket",
    "ed_details_expanded": "Udvid detaljer som standard",
    "ed_note": "Nogle indstillinger afhænger af data fra stationens udbyder (f.eks. kræver prisudvikling og historik prissensorer, og åben/lukket kræver åbningstider), så de virker muligvis ikke for alle udbydere."
  },
  "de": {
    "open": "Geöffnet",
    "closed": "Geschlossen",
    "no_prices": "Noch keine Kraftstoffpreise verfügbar.",
    "more_info": "Mehr Infos",
    "hide_details": "Details ausblenden",
    "show_details": "Details anzeigen",
    "stale": "veraltet",
    "stale_title": "Preis möglicherweise veraltet",
    "history_head": "Preisverlauf ({days} T.)",
    "history_empty": "Noch kein Verlauf – er entsteht, sobald Home Assistant im Laufe der Zeit Preise aufzeichnet.",
    "select_station": "Wähle im Karteneditor eine Fuel-Compare-Tankstelle aus.",
    "invalid_config": "Ungültige Konfiguration",
    "ed_device": "Tankstelle",
    "ed_title": "Titel (optional)",
    "ed_show_movement": "Preisentwicklung anzeigen",
    "ed_show_history": "Preisverlauf anzeigen",
    "ed_show_status": "Geöffnet/geschlossen anzeigen",
    "ed_details_expanded": "Details standardmäßig ausklappen",
    "ed_note": "Einige Optionen hängen von den Daten ab, die der Anbieter der Tankstelle liefert (zum Beispiel benötigen Preisentwicklung und Preisverlauf Preissensoren, Geöffnet/geschlossen benötigt Öffnungszeiten). Daher wirken sie möglicherweise nicht bei jedem Anbieter."
  },
  "el": {
    "open": "Ανοιχτό",
    "closed": "Κλειστό",
    "no_prices": "Δεν υπάρχουν ακόμη διαθέσιμες τιμές καυσίμων.",
    "more_info": "Περισσότερα",
    "hide_details": "Απόκρυψη λεπτομερειών",
    "show_details": "Εμφάνιση λεπτομερειών",
    "stale": "παλιά",
    "stale_title": "Η τιμή ίσως δεν είναι ενημερωμένη",
    "history_head": "Ιστορικό τιμών ({days} ημ.)",
    "history_empty": "Δεν υπάρχει ακόμη ιστορικό — δημιουργείται καθώς το Home Assistant καταγράφει τις τιμές με την πάροδο του χρόνου.",
    "select_station": "Επιλέξτε έναν σταθμό Fuel Compare στον επεξεργαστή της κάρτας.",
    "invalid_config": "Μη έγκυρη διαμόρφωση",
    "ed_device": "Σταθμός",
    "ed_title": "Τίτλος (προαιρετικό)",
    "ed_show_movement": "Εμφάνιση μεταβολής τιμής",
    "ed_show_history": "Εμφάνιση ιστορικού τιμών",
    "ed_show_status": "Εμφάνιση κατάστασης ανοιχτό/κλειστό",
    "ed_details_expanded": "Ανάπτυξη λεπτομερειών από προεπιλογή",
    "ed_note": "Ορισμένες επιλογές εξαρτώνται από τα δεδομένα που παρέχει ο πάροχος του σταθμού (για παράδειγμα, η μεταβολή και το ιστορικό τιμών χρειάζονται αισθητήρες τιμής, ενώ η ένδειξη ανοιχτό/κλειστό χρειάζεται ωράριο λειτουργίας), οπότε ενδέχεται να μην έχουν αποτέλεσμα με όλους τους παρόχους."
  },
  "es": {
    "open": "Abierto",
    "closed": "Cerrado",
    "no_prices": "Aún no hay precios de combustible disponibles.",
    "more_info": "Más información",
    "hide_details": "Ocultar detalles",
    "show_details": "Mostrar detalles",
    "stale": "desactualizado",
    "stale_title": "El precio puede estar desactualizado",
    "history_head": "Historial de precios ({days} d)",
    "history_empty": "Aún no hay historial: se irá generando a medida que Home Assistant registre los precios.",
    "select_station": "Selecciona una estación de Fuel Compare en el editor de la tarjeta.",
    "invalid_config": "Configuración no válida",
    "ed_device": "Estación",
    "ed_title": "Título (opcional)",
    "ed_show_movement": "Mostrar variación del precio",
    "ed_show_history": "Mostrar historial de precios",
    "ed_show_status": "Mostrar abierto/cerrado",
    "ed_details_expanded": "Expandir detalles de forma predeterminada",
    "ed_note": "Algunas opciones dependen de los datos que facilita el proveedor de la estación (por ejemplo, la variación y el historial de precios requieren sensores de precio, y abierto/cerrado requiere el horario de apertura), por lo que puede que no funcionen con todos los proveedores."
  },
  "et": {
    "open": "Avatud",
    "closed": "Suletud",
    "no_prices": "Kütusehindu pole veel saadaval.",
    "more_info": "Rohkem infot",
    "hide_details": "Peida üksikasjad",
    "show_details": "Näita üksikasju",
    "stale": "aegunud",
    "stale_title": "Hind võib olla aegunud",
    "history_head": "Hinnaajalugu ({days} p)",
    "history_empty": "Ajalugu pole veel — see tekib aja jooksul, kui Home Assistant hindu salvestab.",
    "select_station": "Vali kaardi redaktoris Fuel Compare'i tankla.",
    "invalid_config": "Vigane seadistus",
    "ed_device": "Tankla",
    "ed_title": "Pealkiri (valikuline)",
    "ed_show_movement": "Näita hinnamuutust",
    "ed_show_history": "Näita hinnaajalugu",
    "ed_show_status": "Näita avatud/suletud olekut",
    "ed_details_expanded": "Laienda üksikasjad vaikimisi",
    "ed_note": "Mõned valikud sõltuvad andmetest, mida tankla teenusepakkuja edastab (näiteks hinnamuutus ja hinnaajalugu vajavad hinnaandureid, avatud/suletud vajab lahtiolekuaegu), seega ei pruugi need kõigi teenusepakkujate puhul toimida."
  },
  "eu": {
    "open": "Irekita",
    "closed": "Itxita",
    "no_prices": "Oraindik ez dago erregaien preziorik.",
    "more_info": "Informazio gehiago",
    "hide_details": "Ezkutatu xehetasunak",
    "show_details": "Erakutsi xehetasunak",
    "stale": "zaharkitua",
    "stale_title": "Baliteke prezioa zaharkituta egotea",
    "history_head": "Prezioen historia ({days} egun)",
    "history_empty": "Oraindik ez dago historiarik — Home Assistant-ek prezioak denboran zehar erregistratu ahala osatzen da.",
    "select_station": "Hautatu Fuel Compare gasolindegi bat txartelaren editorean.",
    "invalid_config": "Konfigurazio baliogabea",
    "ed_device": "Gasolindegia",
    "ed_title": "Izenburua (aukerakoa)",
    "ed_show_movement": "Erakutsi prezioaren aldaketa",
    "ed_show_history": "Erakutsi prezioen historia",
    "ed_show_status": "Erakutsi irekita/itxita",
    "ed_details_expanded": "Zabaldu xehetasunak lehenespenez",
    "ed_note": "Aukera batzuk gasolindegiaren hornitzaileak ematen dituen datuen araberakoak dira (adibidez, prezioaren aldaketak eta historiak prezio-sentsoreak behar dituzte, eta irekita/itxita egoerak irekiera-ordutegia), beraz, baliteke hornitzaile batzuetan eraginik ez izatea."
  },
  "fi": {
    "open": "Auki",
    "closed": "Suljettu",
    "no_prices": "Polttoainehintoja ei ole vielä saatavilla.",
    "more_info": "Lisätietoja",
    "hide_details": "Piilota tiedot",
    "show_details": "Näytä tiedot",
    "stale": "vanhentunut",
    "stale_title": "Hinta voi olla vanhentunut",
    "history_head": "Hintahistoria ({days} pv)",
    "history_empty": "Ei vielä historiaa — se kertyy, kun Home Assistant tallentaa hintoja ajan mittaan.",
    "select_station": "Valitse Fuel Compare -asema kortin muokkaimessa.",
    "invalid_config": "Virheellinen määritys",
    "ed_device": "Asema",
    "ed_title": "Otsikko (valinnainen)",
    "ed_show_movement": "Näytä hinnanmuutos",
    "ed_show_history": "Näytä hintahistoria",
    "ed_show_status": "Näytä auki/suljettu",
    "ed_details_expanded": "Laajenna tiedot oletuksena",
    "ed_note": "Jotkin asetukset riippuvat tiedoista, joita aseman palveluntarjoaja toimittaa (esimerkiksi hinnanmuutos ja hintahistoria vaativat hinta-antureita ja auki/suljettu-tila vaatii aukioloajat), joten ne eivät välttämättä toimi kaikilla palveluntarjoajilla."
  },
  "fr": {
    "open": "Ouvert",
    "closed": "Fermé",
    "no_prices": "Aucun prix de carburant disponible pour le moment.",
    "more_info": "Plus d'infos",
    "hide_details": "Masquer les détails",
    "show_details": "Afficher les détails",
    "stale": "obsolète",
    "stale_title": "Le prix n'est peut-être plus à jour",
    "history_head": "Historique des prix ({days} j)",
    "history_empty": "Pas encore d'historique : il se constitue au fil du temps à mesure que Home Assistant enregistre les prix.",
    "select_station": "Sélectionnez une station Fuel Compare dans l'éditeur de la carte.",
    "invalid_config": "Configuration invalide",
    "ed_device": "Station",
    "ed_title": "Titre (facultatif)",
    "ed_show_movement": "Afficher l'évolution du prix",
    "ed_show_history": "Afficher l'historique des prix",
    "ed_show_status": "Afficher ouvert/fermé",
    "ed_details_expanded": "Développer les détails par défaut",
    "ed_note": "Certaines options dépendent des données fournies par le fournisseur de la station (par exemple, l'évolution et l'historique des prix nécessitent des capteurs de prix, et l'état ouvert/fermé nécessite les horaires d'ouverture) : elles peuvent donc rester sans effet avec certains fournisseurs."
  },
  "ga": {
    "open": "Ar oscailt",
    "closed": "Dúnta",
    "no_prices": "Níl praghsanna breosla ar fáil fós.",
    "more_info": "Tuilleadh eolais",
    "hide_details": "Folaigh sonraí",
    "show_details": "Taispeáin sonraí",
    "stale": "as dáta",
    "stale_title": "D'fhéadfadh an praghas a bheith as dáta",
    "history_head": "Stair praghsanna ({days} lá)",
    "history_empty": "Níl aon stair ann fós — tógtar í de réir mar a thaifeadann Home Assistant praghsanna le himeacht ama.",
    "select_station": "Roghnaigh stáisiún Fuel Compare in eagarthóir an chárta.",
    "invalid_config": "Cumraíocht neamhbhailí",
    "ed_device": "Stáisiún",
    "ed_title": "Teideal (roghnach)",
    "ed_show_movement": "Taispeáin athrú praghsanna",
    "ed_show_history": "Taispeáin stair praghsanna",
    "ed_show_status": "Taispeáin ar oscailt/dúnta",
    "ed_details_expanded": "Leathnaigh sonraí de réir réamhshocraithe",
    "ed_note": "Braitheann roinnt roghanna ar shonraí a sholáthraíonn soláthraí an stáisiúin (mar shampla, teastaíonn braiteoirí praghsanna le haghaidh athraithe praghsanna agus staire, agus teastaíonn uaireanta oscailte don stádas ar oscailt/dúnta), mar sin seans nach mbeidh éifeacht acu i gcás gach soláthraí."
  },
  "gl": {
    "open": "Aberto",
    "closed": "Pechado",
    "no_prices": "Aínda non hai prezos de combustible dispoñibles.",
    "more_info": "Máis información",
    "hide_details": "Ocultar detalles",
    "show_details": "Mostrar detalles",
    "stale": "desactualizado",
    "stale_title": "O prezo pode estar desactualizado",
    "history_head": "Historial de prezos ({days} d)",
    "history_empty": "Aínda non hai historial: irase creando a medida que Home Assistant rexistre os prezos co tempo.",
    "select_station": "Selecciona unha estación de Fuel Compare no editor da tarxeta.",
    "invalid_config": "Configuración non válida",
    "ed_device": "Estación",
    "ed_title": "Título (opcional)",
    "ed_show_movement": "Mostrar variación do prezo",
    "ed_show_history": "Mostrar historial de prezos",
    "ed_show_status": "Mostrar aberto/pechado",
    "ed_details_expanded": "Despregar detalles por omisión",
    "ed_note": "Algunhas opcións dependen dos datos que achega o provedor da estación (por exemplo, a variación e o historial de prezos precisan sensores de prezo, e aberto/pechado precisa o horario de apertura), polo que poden non ter efecto con todos os provedores."
  },
  "hr": {
    "open": "Otvoreno",
    "closed": "Zatvoreno",
    "no_prices": "Još nema dostupnih cijena goriva.",
    "more_info": "Više informacija",
    "hide_details": "Sakrij detalje",
    "show_details": "Prikaži detalje",
    "stale": "zastarjelo",
    "stale_title": "Cijena možda nije ažurna",
    "history_head": "Povijest cijena ({days} d)",
    "history_empty": "Još nema povijesti — nastaje kako Home Assistant s vremenom bilježi cijene.",
    "select_station": "Odaberite Fuel Compare postaju u uređivaču kartice.",
    "invalid_config": "Neispravna konfiguracija",
    "ed_device": "Postaja",
    "ed_title": "Naslov (neobavezno)",
    "ed_show_movement": "Prikaži kretanje cijene",
    "ed_show_history": "Prikaži povijest cijena",
    "ed_show_status": "Prikaži otvoreno/zatvoreno",
    "ed_details_expanded": "Zadano proširi detalje",
    "ed_note": "Neke opcije ovise o podacima koje pruža izvor podataka postaje (npr. kretanje i povijest cijena zahtijevaju senzore cijena, a otvoreno/zatvoreno zahtijeva radno vrijeme), pa kod nekih pružatelja možda neće imati učinka."
  },
  "hu": {
    "open": "Nyitva",
    "closed": "Zárva",
    "no_prices": "Még nem érhetők el üzemanyagárak.",
    "more_info": "További információ",
    "hide_details": "Részletek elrejtése",
    "show_details": "Részletek megjelenítése",
    "stale": "elavult",
    "stale_title": "Az ár elavult lehet",
    "history_head": "Árelőzmények ({days} nap)",
    "history_empty": "Még nincsenek előzmények – ezek folyamatosan gyűlnek, ahogy a Home Assistant rögzíti az árakat.",
    "select_station": "Válasszon egy Fuel Compare állomást a kártyaszerkesztőben.",
    "invalid_config": "Érvénytelen konfiguráció",
    "ed_device": "Állomás",
    "ed_title": "Cím (nem kötelező)",
    "ed_show_movement": "Árváltozás megjelenítése",
    "ed_show_history": "Árelőzmények megjelenítése",
    "ed_show_status": "Nyitva/zárva állapot megjelenítése",
    "ed_details_expanded": "Részletek alapértelmezett kibontása",
    "ed_note": "Egyes beállítások az állomás szolgáltatója által biztosított adatoktól függenek (például az árváltozáshoz és az előzményekhez árérzékelők, a nyitva/zárva állapothoz nyitvatartási idő szükséges), ezért nem minden szolgáltatónál lehet hatásuk."
  },
  "is": {
    "open": "Opið",
    "closed": "Lokað",
    "no_prices": "Engin eldsneytisverð tiltæk enn.",
    "more_info": "Nánar",
    "hide_details": "Fela upplýsingar",
    "show_details": "Sýna upplýsingar",
    "stale": "úrelt",
    "stale_title": "Verð gæti verið úrelt",
    "history_head": "Verðsaga ({days} d.)",
    "history_empty": "Engin saga enn — hún byggist upp eftir því sem Home Assistant skráir verð.",
    "select_station": "Veldu Fuel Compare-stöð í spjaldaritlinum.",
    "invalid_config": "Ógildar stillingar",
    "ed_device": "Stöð",
    "ed_title": "Titill (valfrjálst)",
    "ed_show_movement": "Sýna verðbreytingar",
    "ed_show_history": "Sýna verðsögu",
    "ed_show_status": "Sýna opið/lokað",
    "ed_details_expanded": "Sýna upplýsingar sjálfgefið",
    "ed_note": "Sumir valkostir ráðast af gögnum sem veitandi stöðvarinnar leggur til (t.d. þurfa verðbreytingar og verðsaga verðskynjara og opið/lokað þarf opnunartíma), svo þeir virka hugsanlega ekki fyrir alla veitendur."
  },
  "it": {
    "open": "Aperto",
    "closed": "Chiuso",
    "no_prices": "Nessun prezzo del carburante ancora disponibile.",
    "more_info": "Altre info",
    "hide_details": "Nascondi dettagli",
    "show_details": "Mostra dettagli",
    "stale": "non aggiornato",
    "stale_title": "Il prezzo potrebbe non essere aggiornato",
    "history_head": "Storico prezzi ({days} gg)",
    "history_empty": "Ancora nessuno storico: si crea man mano che Home Assistant registra i prezzi nel tempo.",
    "select_station": "Seleziona una stazione Fuel Compare nell'editor della scheda.",
    "invalid_config": "Configurazione non valida",
    "ed_device": "Stazione",
    "ed_title": "Titolo (facoltativo)",
    "ed_show_movement": "Mostra variazione prezzo",
    "ed_show_history": "Mostra storico prezzi",
    "ed_show_status": "Mostra aperto/chiuso",
    "ed_details_expanded": "Espandi dettagli per impostazione predefinita",
    "ed_note": "Alcune opzioni dipendono dai dati forniti dal provider della stazione (ad esempio, variazione e storico dei prezzi richiedono i sensori di prezzo, aperto/chiuso richiede gli orari di apertura), quindi potrebbero non avere effetto con tutti i provider."
  },
  "ja": {
    "open": "営業中",
    "closed": "営業時間外",
    "no_prices": "燃料価格はまだありません。",
    "more_info": "詳細情報",
    "hide_details": "詳細を隠す",
    "show_details": "詳細を表示",
    "stale": "古い",
    "stale_title": "価格が古い可能性があります",
    "history_head": "価格履歴（{days}日間）",
    "history_empty": "履歴はまだありません。Home Assistant が価格を記録するにつれて蓄積されます。",
    "select_station": "カードエディターで Fuel Compare のスタンドを選択してください。",
    "invalid_config": "無効な設定です",
    "ed_device": "スタンド",
    "ed_title": "タイトル（任意）",
    "ed_show_movement": "価格の変動を表示",
    "ed_show_history": "価格履歴を表示",
    "ed_show_status": "営業状況を表示",
    "ed_details_expanded": "デフォルトで詳細を展開",
    "ed_note": "一部のオプションは、スタンドのプロバイダーが提供するデータに依存します（例：価格の変動と履歴には価格センサーが、営業状況には営業時間が必要です）。そのため、プロバイダーによっては効果がない場合があります。"
  },
  "ko": {
    "open": "영업 중",
    "closed": "영업 종료",
    "no_prices": "아직 연료 가격 정보가 없습니다.",
    "more_info": "자세히 보기",
    "hide_details": "세부 정보 숨기기",
    "show_details": "세부 정보 보기",
    "stale": "오래됨",
    "stale_title": "가격 정보가 최신이 아닐 수 있습니다",
    "history_head": "가격 기록 ({days}일)",
    "history_empty": "아직 기록이 없습니다. Home Assistant가 가격을 기록하면서 점차 쌓입니다.",
    "select_station": "카드 편집기에서 Fuel Compare 주유소를 선택하세요.",
    "invalid_config": "잘못된 구성",
    "ed_device": "주유소",
    "ed_title": "제목 (선택 사항)",
    "ed_show_movement": "가격 변동 표시",
    "ed_show_history": "가격 기록 표시",
    "ed_show_status": "영업 상태 표시",
    "ed_details_expanded": "기본적으로 세부 정보 펼치기",
    "ed_note": "일부 옵션은 주유소 제공업체가 제공하는 데이터에 따라 달라집니다(예: 가격 변동과 기록은 가격 센서가, 영업 상태는 영업시간 정보가 필요합니다). 따라서 일부 제공업체에서는 적용되지 않을 수 있습니다."
  },
  "lb": {
    "open": "Op",
    "closed": "Zou",
    "no_prices": "Nach keng Brennstoffpräisser disponibel.",
    "more_info": "Méi Infoen",
    "hide_details": "Detailer verstoppen",
    "show_details": "Detailer weisen",
    "stale": "veraalt",
    "stale_title": "Präis kéint veraalt sinn",
    "history_head": "Präisverlaf ({days} D.)",
    "history_empty": "Nach kee Verlaf — en entsteet, wärend Home Assistant mat der Zäit Präisser registréiert.",
    "select_station": "Wielt eng Fuel Compare-Statioun am Kaarten-Editor.",
    "invalid_config": "Ongülteg Konfiguratioun",
    "ed_device": "Statioun",
    "ed_title": "Titel (optional)",
    "ed_show_movement": "Präisännerung weisen",
    "ed_show_history": "Präisverlaf weisen",
    "ed_show_status": "Op/zou weisen",
    "ed_details_expanded": "Detailer standardméisseg opklappen",
    "ed_note": "E puer Optiounen hänke vun den Donnéeën of, déi de Provider vun der Statioun liwwert (zum Beispill brauche Präisännerung a Präisverlaf Präissensoren, an op/zou brauch Ëffnungszäiten), dofir hu se eventuell net bei all Provider en Effekt."
  },
  "lt": {
    "open": "Atidaryta",
    "closed": "Uždaryta",
    "no_prices": "Degalų kainų kol kas nėra.",
    "more_info": "Daugiau informacijos",
    "hide_details": "Slėpti detales",
    "show_details": "Rodyti detales",
    "stale": "pasenusi",
    "stale_title": "Kaina gali būti pasenusi",
    "history_head": "Kainų istorija ({days} d.)",
    "history_empty": "Istorijos dar nėra – ji kaupiama, kai Home Assistant laikui bėgant registruoja kainas.",
    "select_station": "Kortelės redaktoriuje pasirinkite Fuel Compare stotį.",
    "invalid_config": "Neteisinga konfigūracija",
    "ed_device": "Stotis",
    "ed_title": "Pavadinimas (neprivaloma)",
    "ed_show_movement": "Rodyti kainos pokytį",
    "ed_show_history": "Rodyti kainų istoriją",
    "ed_show_status": "Rodyti, ar atidaryta / uždaryta",
    "ed_details_expanded": "Pagal numatytuosius nustatymus išskleisti detales",
    "ed_note": "Kai kurios parinktys priklauso nuo duomenų, kuriuos teikia stoties tiekėjas (pavyzdžiui, kainos pokyčiui ir istorijai reikia kainų jutiklių, o atidarymo / uždarymo būsenai – darbo laiko), todėl su kai kuriais tiekėjais jos gali neveikti."
  },
  "lv": {
    "open": "Atvērts",
    "closed": "Slēgts",
    "no_prices": "Degvielas cenas vēl nav pieejamas.",
    "more_info": "Vairāk informācijas",
    "hide_details": "Paslēpt detaļas",
    "show_details": "Rādīt detaļas",
    "stale": "novecojis",
    "stale_title": "Cena var būt novecojusi",
    "history_head": "Cenu vēsture ({days} d.)",
    "history_empty": "Vēstures vēl nav — tā veidojas, Home Assistant laika gaitā reģistrējot cenas.",
    "select_station": "Kartītes redaktorā izvēlieties Fuel Compare staciju.",
    "invalid_config": "Nederīga konfigurācija",
    "ed_device": "Stacija",
    "ed_title": "Virsraksts (neobligāts)",
    "ed_show_movement": "Rādīt cenu izmaiņas",
    "ed_show_history": "Rādīt cenu vēsturi",
    "ed_show_status": "Rādīt statusu atvērts/slēgts",
    "ed_details_expanded": "Pēc noklusējuma izvērst detaļas",
    "ed_note": "Dažas opcijas ir atkarīgas no datiem, ko nodrošina stacijas pakalpojumu sniedzējs (piemēram, cenu izmaiņām un vēsturei nepieciešami cenu sensori, statusam atvērts/slēgts — darba laiks), tāpēc ne visiem pakalpojumu sniedzējiem tās var darboties."
  },
  "nb": {
    "open": "Åpen",
    "closed": "Stengt",
    "no_prices": "Ingen drivstoffpriser tilgjengelig ennå.",
    "more_info": "Mer info",
    "hide_details": "Skjul detaljer",
    "show_details": "Vis detaljer",
    "stale": "utdatert",
    "stale_title": "Prisen kan være utdatert",
    "history_head": "Prishistorikk ({days} d)",
    "history_empty": "Ingen historikk ennå – den bygges opp etter hvert som Home Assistant registrerer priser over tid.",
    "select_station": "Velg en Fuel Compare-stasjon i kortredigeringen.",
    "invalid_config": "Ugyldig konfigurasjon",
    "ed_device": "Stasjon",
    "ed_title": "Tittel (valgfritt)",
    "ed_show_movement": "Vis prisendring",
    "ed_show_history": "Vis prishistorikk",
    "ed_show_status": "Vis åpen/stengt",
    "ed_details_expanded": "Vis detaljer som standard",
    "ed_note": "Noen valg avhenger av data fra stasjonens leverandør (for eksempel krever prisendring og historikk prissensorer, og åpen/stengt krever åpningstider), så de fungerer kanskje ikke for alle leverandører."
  },
  "nl": {
    "open": "Open",
    "closed": "Gesloten",
    "no_prices": "Nog geen brandstofprijzen beschikbaar.",
    "more_info": "Meer info",
    "hide_details": "Details verbergen",
    "show_details": "Details tonen",
    "stale": "verouderd",
    "stale_title": "Prijs is mogelijk verouderd",
    "history_head": "Prijsgeschiedenis ({days} d)",
    "history_empty": "Nog geen geschiedenis — deze wordt opgebouwd naarmate Home Assistant prijzen vastlegt.",
    "select_station": "Selecteer een Fuel Compare-station in de kaarteditor.",
    "invalid_config": "Ongeldige configuratie",
    "ed_device": "Station",
    "ed_title": "Titel (optioneel)",
    "ed_show_movement": "Prijsverandering tonen",
    "ed_show_history": "Prijsgeschiedenis tonen",
    "ed_show_status": "Open/gesloten tonen",
    "ed_details_expanded": "Details standaard uitklappen",
    "ed_note": "Sommige opties zijn afhankelijk van de gegevens die de provider van het station levert (prijsverandering en geschiedenis vereisen bijvoorbeeld prijssensoren, open/gesloten vereist openingstijden). Ze werken dus mogelijk niet bij elke provider."
  },
  "nn": {
    "open": "Open",
    "closed": "Stengd",
    "no_prices": "Ingen drivstoffprisar tilgjengelege enno.",
    "more_info": "Meir info",
    "hide_details": "Gøym detaljar",
    "show_details": "Vis detaljar",
    "stale": "utdatert",
    "stale_title": "Prisen kan vere utdatert",
    "history_head": "Prishistorikk ({days} d)",
    "history_empty": "Ingen historikk enno — historikken blir bygd opp etter kvart som Home Assistant registrerer prisar.",
    "select_station": "Vel ein Fuel Compare-stasjon i kortredigeringa.",
    "invalid_config": "Ugyldig konfigurasjon",
    "ed_device": "Stasjon",
    "ed_title": "Tittel (valfri)",
    "ed_show_movement": "Vis prisendring",
    "ed_show_history": "Vis prishistorikk",
    "ed_show_status": "Vis open/stengd",
    "ed_details_expanded": "Utvid detaljar som standard",
    "ed_note": "Nokre val er avhengige av data frå leverandøren til stasjonen (til dømes krev prisendring og historikk prissensorar, og open/stengd krev opningstider), så dei har kanskje ikkje verknad for alle leverandørar."
  },
  "pl": {
    "open": "Otwarte",
    "closed": "Zamknięte",
    "no_prices": "Brak jeszcze dostępnych cen paliw.",
    "more_info": "Więcej informacji",
    "hide_details": "Ukryj szczegóły",
    "show_details": "Pokaż szczegóły",
    "stale": "nieaktualne",
    "stale_title": "Cena może być nieaktualna",
    "history_head": "Historia cen ({days} dni)",
    "history_empty": "Brak jeszcze historii — tworzy się w miarę zapisywania cen przez Home Assistant.",
    "select_station": "Wybierz stację Fuel Compare w edytorze karty.",
    "invalid_config": "Nieprawidłowa konfiguracja",
    "ed_device": "Stacja",
    "ed_title": "Tytuł (opcjonalnie)",
    "ed_show_movement": "Pokaż zmiany cen",
    "ed_show_history": "Pokaż historię cen",
    "ed_show_status": "Pokaż status otwarte/zamknięte",
    "ed_details_expanded": "Domyślnie rozwijaj szczegóły",
    "ed_note": "Niektóre opcje zależą od danych dostarczanych przez dostawcę stacji (np. zmiany i historia cen wymagają czujników cen, a status otwarte/zamknięte wymaga godzin otwarcia), więc u niektórych dostawców mogą nie działać."
  },
  "pt": {
    "open": "Aberto",
    "closed": "Fechado",
    "no_prices": "Ainda não há preços de combustível disponíveis.",
    "more_info": "Mais informações",
    "hide_details": "Ocultar detalhes",
    "show_details": "Mostrar detalhes",
    "stale": "desatualizado",
    "stale_title": "O preço pode estar desatualizado",
    "history_head": "Histórico de preços ({days} d)",
    "history_empty": "Ainda sem histórico — será criado à medida que o Home Assistant regista os preços ao longo do tempo.",
    "select_station": "Selecione uma estação Fuel Compare no editor do cartão.",
    "invalid_config": "Configuração inválida",
    "ed_device": "Estação",
    "ed_title": "Título (opcional)",
    "ed_show_movement": "Mostrar variação de preço",
    "ed_show_history": "Mostrar histórico de preços",
    "ed_show_status": "Mostrar aberto/fechado",
    "ed_details_expanded": "Expandir detalhes por predefinição",
    "ed_note": "Algumas opções dependem dos dados fornecidos pelo fornecedor da estação (por exemplo, a variação e o histórico de preços precisam de sensores de preço e o estado aberto/fechado precisa do horário de funcionamento), pelo que podem não ter efeito em todos os fornecedores."
  },
  "ro": {
    "open": "Deschis",
    "closed": "Închis",
    "no_prices": "Încă nu sunt disponibile prețuri la carburanți.",
    "more_info": "Mai multe informații",
    "hide_details": "Ascunde detaliile",
    "show_details": "Afișează detaliile",
    "stale": "neactualizat",
    "stale_title": "Este posibil ca prețul să nu fie actualizat",
    "history_head": "Istoric prețuri ({days} z)",
    "history_empty": "Încă nu există istoric — acesta se formează pe măsură ce Home Assistant înregistrează prețurile în timp.",
    "select_station": "Selectați o stație Fuel Compare în editorul cardului.",
    "invalid_config": "Configurație nevalidă",
    "ed_device": "Stație",
    "ed_title": "Titlu (opțional)",
    "ed_show_movement": "Afișează evoluția prețului",
    "ed_show_history": "Afișează istoricul prețurilor",
    "ed_show_status": "Afișează deschis/închis",
    "ed_details_expanded": "Extinde implicit detaliile",
    "ed_note": "Unele opțiuni depind de datele oferite de furnizorul stației (de exemplu, evoluția și istoricul prețurilor necesită senzori de preț, iar deschis/închis necesită programul de funcționare), așa că este posibil să nu aibă efect pentru toți furnizorii."
  },
  "ru": {
    "open": "Открыто",
    "closed": "Закрыто",
    "no_prices": "Цены на топливо пока недоступны.",
    "more_info": "Подробнее",
    "hide_details": "Скрыть подробности",
    "show_details": "Показать подробности",
    "stale": "устарело",
    "stale_title": "Цена может быть устаревшей",
    "history_head": "История цен ({days} дн.)",
    "history_empty": "Истории пока нет — она формируется по мере того, как Home Assistant записывает цены.",
    "select_station": "Выберите станцию Fuel Compare в редакторе карточки.",
    "invalid_config": "Неверная конфигурация",
    "ed_device": "Станция",
    "ed_title": "Заголовок (необязательно)",
    "ed_show_movement": "Показывать изменение цены",
    "ed_show_history": "Показывать историю цен",
    "ed_show_status": "Показывать «открыто/закрыто»",
    "ed_details_expanded": "Разворачивать подробности по умолчанию",
    "ed_note": "Некоторые параметры зависят от данных, которые предоставляет поставщик станции (например, для изменения и истории цен нужны датчики цен, а для статуса «открыто/закрыто» — часы работы), поэтому они могут работать не для всех поставщиков."
  },
  "sk": {
    "open": "Otvorené",
    "closed": "Zatvorené",
    "no_prices": "Zatiaľ nie sú k dispozícii žiadne ceny palív.",
    "more_info": "Viac informácií",
    "hide_details": "Skryť podrobnosti",
    "show_details": "Zobraziť podrobnosti",
    "stale": "neaktuálne",
    "stale_title": "Cena nemusí byť aktuálna",
    "history_head": "História cien ({days} d)",
    "history_empty": "Zatiaľ žiadna história — vytvára sa postupne, ako Home Assistant zaznamenáva ceny.",
    "select_station": "V editore karty vyberte stanicu Fuel Compare.",
    "invalid_config": "Neplatná konfigurácia",
    "ed_device": "Stanica",
    "ed_title": "Názov (voliteľné)",
    "ed_show_movement": "Zobraziť vývoj ceny",
    "ed_show_history": "Zobraziť históriu cien",
    "ed_show_status": "Zobraziť otvorené/zatvorené",
    "ed_details_expanded": "Predvolene rozbaliť podrobnosti",
    "ed_note": "Niektoré možnosti závisia od údajov, ktoré dodáva poskytovateľ stanice (napríklad vývoj a história cien vyžadujú cenové senzory, otvorené/zatvorené vyžaduje otváracie hodiny), preto nemusia fungovať pri každom poskytovateľovi."
  },
  "sl": {
    "open": "Odprto",
    "closed": "Zaprto",
    "no_prices": "Cene goriv še niso na voljo.",
    "more_info": "Več informacij",
    "hide_details": "Skrij podrobnosti",
    "show_details": "Prikaži podrobnosti",
    "stale": "zastarelo",
    "stale_title": "Cena je morda zastarela",
    "history_head": "Zgodovina cen ({days} d)",
    "history_empty": "Zgodovine še ni — nastaja sproti, ko Home Assistant beleži cene.",
    "select_station": "V urejevalniku kartice izberite postajo Fuel Compare.",
    "invalid_config": "Neveljavna konfiguracija",
    "ed_device": "Postaja",
    "ed_title": "Naslov (neobvezno)",
    "ed_show_movement": "Prikaži gibanje cene",
    "ed_show_history": "Prikaži zgodovino cen",
    "ed_show_status": "Prikaži odprto/zaprto",
    "ed_details_expanded": "Privzeto razširi podrobnosti",
    "ed_note": "Nekatere možnosti so odvisne od podatkov, ki jih zagotavlja ponudnik postaje (gibanje in zgodovina cen na primer potrebujeta senzorje cen, stanje odprto/zaprto pa podatke o delovnem času), zato morda ne delujejo pri vseh ponudnikih."
  },
  "sq": {
    "open": "Hapur",
    "closed": "Mbyllur",
    "no_prices": "Ende nuk ka çmime karburanti.",
    "more_info": "Më shumë informacion",
    "hide_details": "Fshih detajet",
    "show_details": "Shfaq detajet",
    "stale": "i vjetëruar",
    "stale_title": "Çmimi mund të jetë i vjetëruar",
    "history_head": "Historiku i çmimeve ({days} ditë)",
    "history_empty": "Ende nuk ka historik — ai krijohet ndërsa Home Assistant regjistron çmimet me kalimin e kohës.",
    "select_station": "Zgjidhni një stacion Fuel Compare në redaktuesin e kartës.",
    "invalid_config": "Konfigurim i pavlefshëm",
    "ed_device": "Stacioni",
    "ed_title": "Titulli (opsional)",
    "ed_show_movement": "Shfaq ndryshimin e çmimit",
    "ed_show_history": "Shfaq historikun e çmimeve",
    "ed_show_status": "Shfaq hapur/mbyllur",
    "ed_details_expanded": "Zgjero detajet si parazgjedhje",
    "ed_note": "Disa opsione varen nga të dhënat që jep ofruesi i stacionit (për shembull, ndryshimi dhe historiku i çmimit kërkojnë sensorë çmimi, hapur/mbyllur kërkon orarin e punës), prandaj mund të mos kenë efekt për çdo ofrues."
  },
  "sr": {
    "open": "Отворено",
    "closed": "Затворено",
    "no_prices": "Цене горива још нису доступне.",
    "more_info": "Више информација",
    "hide_details": "Сакриј детаље",
    "show_details": "Прикажи детаље",
    "stale": "застарело",
    "stale_title": "Цена је можда застарела",
    "history_head": "Историја цена ({days} д)",
    "history_empty": "Историја још не постоји — формира се како Home Assistant током времена бележи цене.",
    "select_station": "Изаберите Fuel Compare станицу у уређивачу картице.",
    "invalid_config": "Неважећа конфигурација",
    "ed_device": "Станица",
    "ed_title": "Наслов (опционо)",
    "ed_show_movement": "Прикажи кретање цене",
    "ed_show_history": "Прикажи историју цена",
    "ed_show_status": "Прикажи отворено/затворено",
    "ed_details_expanded": "Подразумевано прошири детаље",
    "ed_note": "Неке опције зависе од података које пружа добављач станице (на пример, за кретање и историју цена потребни су сензори цена, а за статус отворено/затворено потребно је радно време), па можда неће имати ефекта код свих добављача."
  },
  "sv": {
    "open": "Öppen",
    "closed": "Stängd",
    "no_prices": "Inga bränslepriser tillgängliga ännu.",
    "more_info": "Mer info",
    "hide_details": "Dölj detaljer",
    "show_details": "Visa detaljer",
    "stale": "inaktuellt",
    "stale_title": "Priset kan vara inaktuellt",
    "history_head": "Prishistorik ({days} d)",
    "history_empty": "Ingen historik ännu – den byggs upp allteftersom Home Assistant registrerar priser.",
    "select_station": "Välj en Fuel Compare-station i kortredigeraren.",
    "invalid_config": "Ogiltig konfiguration",
    "ed_device": "Station",
    "ed_title": "Titel (valfritt)",
    "ed_show_movement": "Visa prisförändring",
    "ed_show_history": "Visa prishistorik",
    "ed_show_status": "Visa öppet/stängt",
    "ed_details_expanded": "Expandera detaljer som standard",
    "ed_note": "Vissa alternativ beror på data som stationens leverantör tillhandahåller (till exempel kräver prisförändring och historik prissensorer, och öppet/stängt kräver öppettider), så de kanske inte har någon effekt för alla leverantörer."
  },
  "tr": {
    "open": "Açık",
    "closed": "Kapalı",
    "no_prices": "Henüz yakıt fiyatı yok.",
    "more_info": "Daha fazla bilgi",
    "hide_details": "Ayrıntıları gizle",
    "show_details": "Ayrıntıları göster",
    "stale": "eski",
    "stale_title": "Fiyat güncel olmayabilir",
    "history_head": "Fiyat geçmişi ({days} gün)",
    "history_empty": "Henüz geçmiş yok. Home Assistant fiyatları kaydettikçe oluşacak.",
    "select_station": "Kart düzenleyicisinde bir Fuel Compare istasyonu seçin.",
    "invalid_config": "Geçersiz yapılandırma",
    "ed_device": "İstasyon",
    "ed_title": "Başlık (isteğe bağlı)",
    "ed_show_movement": "Fiyat değişimini göster",
    "ed_show_history": "Fiyat geçmişini göster",
    "ed_show_status": "Açık/kapalı durumunu göster",
    "ed_details_expanded": "Ayrıntıları varsayılan olarak genişlet",
    "ed_note": "Bazı seçenekler istasyonun sağlayıcısının sunduğu verilere bağlıdır (örneğin fiyat değişimi ve geçmişi için fiyat sensörleri, açık/kapalı durumu için çalışma saatleri gerekir), bu nedenle her sağlayıcıda etkili olmayabilir."
  },
  "uk": {
    "open": "Відчинено",
    "closed": "Зачинено",
    "no_prices": "Ціни на пальне поки що недоступні.",
    "more_info": "Докладніше",
    "hide_details": "Сховати деталі",
    "show_details": "Показати деталі",
    "stale": "застаріла",
    "stale_title": "Ціна може бути застарілою",
    "history_head": "Історія цін ({days} дн.)",
    "history_empty": "Історії ще немає — вона накопичується в міру того, як Home Assistant записує ціни.",
    "select_station": "Виберіть станцію Fuel Compare в редакторі картки.",
    "invalid_config": "Недійсна конфігурація",
    "ed_device": "Станція",
    "ed_title": "Заголовок (необов'язково)",
    "ed_show_movement": "Показувати зміну ціни",
    "ed_show_history": "Показувати історію цін",
    "ed_show_status": "Показувати статус «відчинено/зачинено»",
    "ed_details_expanded": "Розгортати деталі за замовчуванням",
    "ed_note": "Деякі параметри залежать від даних, які надає постачальник даних станції (наприклад, для зміни та історії цін потрібні датчики цін, а для статусу «відчинено/зачинено» — години роботи), тому можуть працювати не з усіма постачальниками."
  },
  "zh-Hans": {
    "open": "营业中",
    "closed": "已打烊",
    "no_prices": "暂无燃油价格。",
    "more_info": "更多信息",
    "hide_details": "隐藏详情",
    "show_details": "显示详情",
    "stale": "已过时",
    "stale_title": "价格可能已过时",
    "history_head": "价格历史（{days}天）",
    "history_empty": "暂无历史记录——随着 Home Assistant 持续记录价格，历史将逐步生成。",
    "select_station": "请在卡片编辑器中选择一个 Fuel Compare 加油站。",
    "invalid_config": "配置无效",
    "ed_device": "加油站",
    "ed_title": "标题（可选）",
    "ed_show_movement": "显示价格变动",
    "ed_show_history": "显示价格历史",
    "ed_show_status": "显示营业状态",
    "ed_details_expanded": "默认展开详情",
    "ed_note": "部分选项取决于该加油站数据提供方提供的数据（例如价格变动和价格历史需要价格传感器，营业状态需要营业时间），因此对某些提供方可能不起作用。"
  },
  "zh-Hant": {
    "open": "營業中",
    "closed": "已打烊",
    "no_prices": "目前尚無油價資料。",
    "more_info": "更多資訊",
    "hide_details": "隱藏詳細資訊",
    "show_details": "顯示詳細資訊",
    "stale": "過時",
    "stale_title": "價格可能已過時",
    "history_head": "價格歷史（{days} 天）",
    "history_empty": "尚無歷史記錄，Home Assistant 會隨時間記錄價格並逐步建立。",
    "select_station": "請在卡片編輯器中選擇 Fuel Compare 加油站。",
    "invalid_config": "設定無效",
    "ed_device": "加油站",
    "ed_title": "標題（選填）",
    "ed_show_movement": "顯示價格變動",
    "ed_show_history": "顯示價格歷史",
    "ed_show_status": "顯示營業狀態",
    "ed_details_expanded": "預設展開詳細資訊",
    "ed_note": "部分選項取決於加油站資料來源提供的資料（例如價格變動與價格歷史需要價格感測器，營業狀態需要營業時間），因此並非對所有資料來源都有作用。"
  }
};

// Card-only text in the HA user's language (exact code, then base language
// e.g. pt-BR → pt). setConfig() runs before hass exists, hence the <html lang>.
function cardText(hass, key) {
  const lang =
    hass?.locale?.language || hass?.language || globalThis.document?.documentElement?.lang || "en";
  return (CARD_STRINGS[lang] || CARD_STRINGS[lang.split("-")[0]] || CARD_STRINGS.en)[key];
}

// Fuel / info / facility labels reuse the integration's translated entity
// names (every key below is the entity translation_key). The English label is
// only used until HA has loaded the integration's translations.
function entityLabel(hass, platform, key, fallback) {
  return hass?.localize?.(`component.${DOMAIN}.entity.${platform}.${key}.name`) || fallback;
}

const HISTORY_DAYS = 7;

// Card editor toggles — all always shown (not gated on the station's data).
const EDITOR_TOGGLES = ["show_movement", "show_history", "show_status", "details_expanded"];

// Signed price change at the card's display precision (max 3 decimals), or ""
// when the move is too small to show (|change| < 0.0005 would render "-0.00"
// next to a coloured arrow). The tile then shows the flat "unchanged" marker.
function formatDelta(change) {
  if (!Number.isFinite(change) || Math.round(Math.abs(change) * 1000) === 0) return "";
  return `${change > 0 ? "+" : ""}${change.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 3,
  })}`;
}

// Build an SVG polyline "x,y x,y …" for a sparkline from a series of numbers,
// scaled to fit a w×h box (y inverted so higher price = higher on screen).
// Pure + exported-ish for unit testing. Returns "" for < 2 points.
function sparklinePoints(values, w, h, pad = 1) {
  const nums = (values || []).filter((v) => typeof v === "number" && isFinite(v));
  if (nums.length < 2) return "";
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const span = max - min || 1; // flat series → a centred flat line
  const stepX = (w - 2 * pad) / (nums.length - 1);
  return nums
    .map((v, i) => {
      const x = pad + i * stepX;
      const y = pad + (h - 2 * pad) * (1 - (v - min) / span);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

// Station info sensors that can appear under the "more info" toggle, by the
// tail of their entity_id (translation_key). kind drives how the value shows.
const INFO_FIELDS = [
  { suffix: "address", label: "Address", kind: "text" },
  { suffix: "county", label: "County", kind: "text" },
  { suffix: "location", label: "Location", kind: "text" },
  { suffix: "phone", label: "Phone", kind: "tel" },
  { suffix: "website", label: "Website", kind: "url" },
  { suffix: "station_page_url", label: "Station page", kind: "url" },
  { suffix: "opening_hours", label: "Opening hours", kind: "text" },
  { suffix: "working_hours", label: "Working hours", kind: "text" },
  { suffix: "amenities", label: "Amenities", kind: "text" },
  { suffix: "price_confidence", label: "Price confidence", kind: "text" },
  { suffix: "price_last_updated", label: "Price updated (source)", kind: "timestamp" },
  { suffix: "last_successful_fetch", label: "Last fetched", kind: "timestamp" },
];

// Facility binary_sensors shown as chips when present + "on".
const FACILITIES = [
  { suffix: "has_shop", label: "Shop", icon: "mdi:shopping" },
  { suffix: "has_toilet", label: "Toilet", icon: "mdi:toilet" },
  { suffix: "has_car_wash", label: "Car wash", icon: "mdi:car-wash" },
  { suffix: "has_atm", label: "ATM", icon: "mdi:atm" },
  { suffix: "has_electric_charging", label: "EV charging", icon: "mdi:ev-station" },
  { suffix: "has_disabled_access", label: "Accessible", icon: "mdi:wheelchair-accessibility" },
  { suffix: "accepts_cash", label: "Cash", icon: "mdi:cash" },
  { suffix: "accepts_cards", label: "Cards", icon: "mdi:credit-card" },
  { suffix: "accepts_contactless", label: "Contactless", icon: "mdi:contactless-payment" },
];

window.customCards = window.customCards || [];
window.customCards.push({
  type: "fuelcompare-card",
  name: "Fuel Compare Card",
  description:
    "Fancy fuel-price board for a Fuel Compare station: per-fuel tiles with price-movement arrows, open/closed status and brand.",
  preview: true,
  documentationURL:
    "https://github.com/italo-lombardi/Home-Assistant-FuelCompare",
});

class FuelCompareCard extends LitElement {
  static get properties() {
    return {
      hass: {},
      _config: {},
      _expanded: { state: true },
      _history: { state: true },
    };
  }

  // Minimal valid config so the card picker renders immediately: auto-pick the
  // first fuelcompare_ie device, else leave blank for the editor.
  static getStubConfig(hass) {
    let device = "";
    if (hass) {
      const ids = Object.values(hass.entities || {})
        .filter((e) => e.platform === DOMAIN && e.device_id)
        .map((e) => e.device_id);
      device = ids[0] || "";
    }
    return { type: "custom:fuelcompare-card", device };
  }

  static async getConfigElement() {
    await customElements.whenDefined("ha-form");
    return document.createElement("fuelcompare-card-editor");
  }

  setConfig(config) {
    if (!config || typeof config !== "object") {
      throw new Error(cardText(this.hass, "invalid_config"));
    }
    this._config = {
      show_movement: true,
      show_status: true,
      show_history: true,
      details_expanded: false,
      ...config,
    };
    // Seed the collapsible More-info state from config: default collapsed,
    // or start expanded when details_expanded is on.
    this._expanded = this._config.details_expanded === true;
  }

  getCardSize() {
    return 3;
  }

  // ── data binding ──────────────────────────────────────────────────────────

  // All of a station's entities share device_id; price entities are
  // sensor.<...> with unique_id suffix == fuel key. We resolve via the entity
  // registry (hass.entities) filtered to this device + the fuelcompare_ie
  // platform, then read live state from hass.states.
  _deviceEntities() {
    const dev = this._config.device;
    if (!dev || !this.hass) return [];
    return Object.values(this.hass.entities || {}).filter(
      (e) => e.device_id === dev && e.platform === DOMAIN
    );
  }

  // Live states for this device's entities. We bind off LIVE STATE, not the
  // entity-registry unique_id: the frontend hass.entities registry does NOT
  // carry unique_id, so matching on it finds nothing (the "No fuel prices"
  // bug). The price sensors expose a `fuel_type` state attribute, which IS
  // frontend-visible, so that is the reliable key.
  _deviceStates() {
    const out = [];
    for (const e of this._deviceEntities()) {
      const st = this.hass.states[e.entity_id];
      if (st) out.push(st);
    }
    return out;
  }

  // The price state for a fuel key, matched by its `fuel_type` attribute.
  _priceState(fuelKey) {
    return this._deviceStates().find(
      (st) => st.attributes && st.attributes.fuel_type === fuelKey
    );
  }

  // A non-price entity (brand / provider label / info row / facility /
  // is_open) by its translation_key, which hass.entities DOES carry and which
  // survives entity renames and old entity_ids (e.g. "..._opening_hours_osm"
  // from the former "Opening Hours (OSM)" name). Falls back to the entity_id
  // tail for a registry entry without a translation_key.
  _byIdSuffix(suffix, domainPrefix) {
    const ents = this._deviceEntities().filter(
      (e) => !domainPrefix || e.entity_id.startsWith(domainPrefix)
    );
    const hit =
      ents.find((e) => e.translation_key === suffix) ||
      ents.find((e) => !e.translation_key && e.entity_id.endsWith(`_${suffix}`));
    return hit ? this.hass.states[hit.entity_id] : undefined;
  }

  _openState() {
    return this._byIdSuffix("is_open", "binary_sensor.");
  }

  _deviceName() {
    const dev = this.hass?.devices?.[this._config.device];
    return this._config.title || dev?.name_by_user || dev?.name || "Fuel Compare";
  }

  // Open HA's more-info dialog for an entity — the standard click behaviour,
  // same event the built-in cards fire.
  _moreInfo(entityId) {
    if (typeof entityId !== "string" || !entityId) return;
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        detail: { entityId },
        bubbles: true,
        composed: true,
      })
    );
  }

  _toggleExpanded() {
    this._expanded = !this._expanded;
  }

  // A usable http(s) URL or null. Guards against provider-supplied
  // "javascript:"/"data:" schemes — Lit does NOT sanitize an href, so only an
  // explicit http(s) value is allowed to become a link; anything else renders
  // as plain text by the caller.
  _safeUrl(raw) {
    if (typeof raw !== "string") return null;
    return /^https?:\/\//i.test(raw.trim()) ? raw.trim() : null;
  }

  _hasValue(st) {
    return (
      st &&
      st.state != null &&
      st.state !== "" &&
      st.state !== "unknown" &&
      st.state !== "unavailable"
    );
  }

  // Present info rows: {label, kind, value, entity_id}. Only fields whose
  // sensor exists on the device AND has a non-empty value are returned.
  _infoRows() {
    const rows = [];
    for (const f of INFO_FIELDS) {
      const st = this._byIdSuffix(f.suffix, "sensor.");
      if (this._hasValue(st)) {
        rows.push({ label: entityLabel(this.hass, "sensor", f.suffix, f.label), kind: f.kind, value: st.state, entity_id: st.entity_id });
      }
    }
    return rows;
  }

  // Facility chips that are present AND currently "on".
  _facilityChips() {
    const chips = [];
    for (const f of FACILITIES) {
      const st = this._byIdSuffix(f.suffix, "binary_sensor.");
      if (st && st.state === "on") {
        chips.push({ label: entityLabel(this.hass, "binary_sensor", f.suffix, f.label), icon: f.icon });
      }
    }
    return chips;
  }

  // ── price history (sparkline) ───────────────────────────────────────────────

  // Lit lifecycle: after a render, fetch history if the device changed. Guarded
  // by a key so it does NOT refetch on every hass state tick (only when the set
  // of price entities changes), and skipped entirely when show_history is off.
  updated() {
    // Ask HA once for this integration's entity names (entityLabel); the
    // frontend may not have loaded them yet. HA re-renders with new hass.
    if (this.hass && !this._entityTrRequested) {
      this._entityTrRequested = true;
      this.hass.loadBackendTranslation?.("entity", DOMAIN)?.catch(() => {});
    }
    if (this._config && this._config.show_history !== false) {
      this._maybeFetchHistory();
    }
  }

  async _maybeFetchHistory() {
    if (!this.hass || !this._config || !this._config.device) return;
    const priceEntities = FUEL_KEYS.map((k) => this._priceState(k))
      .filter(Boolean)
      .map((st) => st.entity_id);
    const key = `${this._config.device}|${priceEntities.sort().join(",")}`;
    if (!priceEntities.length || key === this._historyKey) return;
    this._historyKey = key; // claim before await so concurrent renders don't re-enter

    const end = new Date();
    const start = new Date(end.getTime() - HISTORY_DAYS * 86400000);
    try {
      const stats = await this.hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        statistic_ids: priceEntities,
        period: "hour",
        types: ["mean"],
      });
      const out = {};
      for (const eid of priceEntities) {
        const series = (stats && stats[eid]) || [];
        out[eid] = series
          .map((p) => (typeof p.mean === "number" ? p.mean : null))
          .filter((v) => v !== null);
      }
      this._history = out;
    } catch (err) {
      // Recorder/statistics unavailable — leave history empty, no crash.
      this._history = {};
    }
  }

  _renderSparklines() {
    if (this._config.show_history === false) return "";
    const series = [];
    for (const key of FUEL_KEYS) {
      const st = this._priceState(key);
      if (!st) continue;
      const vals = (this._history && this._history[st.entity_id]) || [];
      series.push({ key, label: entityLabel(this.hass, "sensor", key, FUELS[key].label), vals });
    }
    if (series.length === 0) return "";
    const anyData = series.some((s) => s.vals.length >= 2);
    return html`
      <div class="spark-block">
        <div class="spark-head">
          ${cardText(this.hass, "history_head").replace("{days}", HISTORY_DAYS)}
        </div>
        ${anyData
          ? series.map((s) => this._sparkRow(s))
          : html`<div class="spark-empty">${cardText(this.hass, "history_empty")}</div>`}
      </div>
    `;
  }

  _sparkRow(s) {
    const pts = sparklinePoints(s.vals, 120, 24);
    if (!pts) return "";
    const last = s.vals[s.vals.length - 1];
    const first = s.vals[0];
    const cls = last > first ? "up" : last < first ? "down" : "flat";
    return html`
      <div class="spark-row">
        <span class="spark-label">${s.label}</span>
        <svg class="spark ${cls}" viewBox="0 0 120 24" preserveAspectRatio="none">
          <polyline points=${pts}></polyline>
        </svg>
      </div>
    `;
  }

  render() {
    if (!this.hass || !this._config) return html``;
    if (!this._config.device) {
      return html`<ha-card
        ><div class="empty">${cardText(this.hass, "select_station")}</div></ha-card
      >`;
    }

    // Collect the fuel price states that exist AND have a numeric value.
    const tiles = [];
    for (const key of FUEL_KEYS) {
      const st = this._priceState(key);
      if (!st) continue;
      const val = Number(st.state);
      if (
        st.state == null ||
        st.state === "unknown" ||
        st.state === "unavailable" ||
        Number.isNaN(val)
      ) {
        continue;
      }
      tiles.push({
        key,
        entity_id: st.entity_id,
        value: val,
        unit: st.attributes.unit_of_measurement || "",
        direction: st.attributes.price_direction || null,
        change: st.attributes.price_change,
        stale: st.attributes.price_is_stale === true,
        icon: FUELS[key].icon,
        label: entityLabel(this.hass, "sensor", key, FUELS[key].label),
      });
    }

    const brand = this._byIdSuffix("brand", "sensor.");
    const provider = this._byIdSuffix("provider_label", "sensor.");
    const isOpen = this._openState();
    const subtitle =
      (brand && brand.state && brand.state !== "unknown" ? brand.state : "") ||
      (provider && provider.state !== "unknown" ? provider.state : "");

    return html`
      <ha-card>
        <div class="header">
          <div class="titles">
            <div class="title">${this._deviceName()}</div>
            ${subtitle ? html`<div class="subtitle">${subtitle}</div>` : ""}
          </div>
          ${this._config.show_status && isOpen && (isOpen.state === "on" || isOpen.state === "off")
            ? html`<div class="pill ${isOpen.state === "on" ? "open" : "closed"}">
                ${cardText(this.hass, isOpen.state === "on" ? "open" : "closed")}
              </div>`
            : ""}
        </div>
        ${tiles.length === 0
          ? html`<div class="empty">${cardText(this.hass, "no_prices")}</div>`
          : html`<div class="grid">
              ${tiles.map((t) => this._tile(t))}
            </div>`}
        ${this._renderMoreInfo()}
      </ha-card>
    `;
  }

  _renderMoreInfo() {
    const rows = this._infoRows();
    const chips = this._facilityChips();
    const sparklines = this._renderSparklines();
    if (rows.length === 0 && chips.length === 0 && sparklines === "") return "";
    return html`
      <div class="more">
        <button
          class="more-toggle"
          aria-expanded=${this._expanded ? "true" : "false"}
          @click=${this._toggleExpanded}
        >
          <ha-icon icon="mdi:chevron-${this._expanded ? "up" : "down"}"></ha-icon>
          ${cardText(this.hass, this._expanded ? "hide_details" : "more_info")}
        </button>
        ${this._expanded
          ? html`<div class="more-body">
              ${rows.length
                ? html`<table class="info">
                    ${rows.map(
                      (r) => html`<tr>
                        <td class="k">${r.label}</td>
                        <td class="v">${this._renderInfoValue(r)}</td>
                      </tr>`
                    )}
                  </table>`
                : ""}
              ${chips.length
                ? html`<div class="chips">
                    ${chips.map(
                      (c) => html`<span class="chip"
                        ><ha-icon icon="${c.icon}"></ha-icon>${c.label}</span
                      >`
                    )}
                  </div>`
                : ""}
              ${sparklines}
            </div>`
          : ""}
      </div>
    `;
  }

  _renderInfoValue(r) {
    if (r.kind === "url") {
      const url = this._safeUrl(r.value);
      // Only a verified http(s) URL becomes a link; anything else is text
      // (prevents a provider-supplied javascript:/data: href from executing).
      return url
        ? html`<a href=${url} target="_blank" rel="noopener noreferrer"
            >${r.value}</a
          >`
        : html`${r.value}`;
    }
    if (r.kind === "tel") {
      // Allow a tel: link only for a plain phone-number-shaped string.
      return /^[+0-9()\-\s]+$/.test(r.value)
        ? html`<a href=${`tel:${r.value.replace(/\s+/g, "")}`}>${r.value}</a>`
        : html`${r.value}`;
    }
    if (r.kind === "timestamp") {
      // The TIMESTAMP sensors carry an ISO datetime. Render a live relative
      // time ("2 hours ago"), with the full absolute timestamp on hover —
      // ha-relative-time is HA's own element, used by the built-in cards.
      const d = new Date(r.value);
      if (Number.isNaN(d.getTime())) return html`${r.value}`;
      return html`<ha-relative-time
        .hass=${this.hass}
        .datetime=${d}
        title=${d.toLocaleString()}
      ></ha-relative-time>`;
    }
    return html`${r.value}`;
  }

  _tile(t) {
    // Show the signed change amount next to the arrow, so movement is actually
    // legible (an arrow alone is easy to miss). A move below display precision
    // is shown as unchanged rather than a coloured arrow beside "-0.00".
    const delta = formatDelta(t.change);
    let dir = this._config.show_movement ? t.direction : null;
    if (!delta && (dir === "up" || dir === "down")) dir = "unchanged";
    const arrow =
      dir === "up" ? "▲" : dir === "down" ? "▼" : dir === "unchanged" ? "▬" : "";
    const dirClass =
      dir === "up" ? "up" : dir === "down" ? "down" : dir === "unchanged" ? "flat" : "";
    const price = t.value.toLocaleString(undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 3,
    });
    return html`
      <div
        class="tile ${t.stale ? "stale" : ""}"
        role="button"
        tabindex="0"
        title=${cardText(this.hass, "show_details")}
        @click=${() => this._moreInfo(t.entity_id)}
        @keydown=${(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            this._moreInfo(t.entity_id);
          }
        }}
      >
        <div class="tile-top">
          <ha-icon icon="${t.icon}"></ha-icon>
          ${t.stale ? html`<span class="badge" title=${cardText(this.hass, "stale_title")}
                >${cardText(this.hass, "stale")}</span
              >` : ""}
        </div>
        <div class="price">
          ${t.unit ? html`<span class="cur">${t.unit}</span>` : ""}${price}
        </div>
        ${arrow
          ? html`<div class="movement ${dirClass}">
              <span class="arrow">${arrow}</span>${delta
                ? html`<span class="delta">${delta}</span>`
                : ""}
            </div>`
          : ""}
        <div class="label">${t.label}</div>
      </div>
    `;
  }

  static get styles() {
    return css`
      ha-card {
        padding: 16px;
      }
      .header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 14px;
      }
      .title {
        font-size: 1.3rem;
        font-weight: 600;
        line-height: 1.2;
      }
      .subtitle {
        font-size: 0.85rem;
        color: var(--secondary-text-color);
      }
      .pill {
        font-size: 0.75rem;
        font-weight: 600;
        padding: 3px 10px;
        border-radius: 999px;
        text-transform: uppercase;
        letter-spacing: 0.04em;
      }
      .pill.open {
        color: #1b5e20;
        background: #c8e6c9;
      }
      .pill.closed {
        color: #b71c1c;
        background: #ffcdd2;
      }
      .grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
        gap: 10px;
      }
      .tile {
        background: var(--secondary-background-color);
        border-radius: 14px;
        padding: 12px;
        display: flex;
        flex-direction: column;
        gap: 4px;
        cursor: pointer;
        transition: transform 0.1s ease;
      }
      .tile:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .tile:hover {
        transform: translateY(-2px);
      }
      .tile.stale {
        opacity: 0.6;
      }
      .tile-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        color: var(--state-icon-color, var(--primary-text-color));
      }
      .badge {
        font-size: 0.6rem;
        font-weight: 700;
        text-transform: uppercase;
        color: #e65100;
        background: #fff3e0;
        padding: 1px 6px;
        border-radius: 6px;
      }
      .price {
        font-size: 1.35rem;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
      }
      .cur {
        font-size: 0.85rem;
        font-weight: 600;
        color: var(--secondary-text-color);
        margin-right: 2px;
      }
      .movement {
        display: flex;
        align-items: center;
        gap: 3px;
        font-size: 0.8rem;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
      }
      .movement.up {
        color: #c62828;
      }
      .movement.down {
        color: #2e7d32;
      }
      .movement.flat {
        color: var(--secondary-text-color);
      }
      .arrow {
        font-size: 0.85rem;
      }
      .label {
        font-size: 0.8rem;
        color: var(--secondary-text-color);
      }
      .empty {
        padding: 20px;
        text-align: center;
        color: var(--secondary-text-color);
      }
      .more {
        margin-top: 12px;
        border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
        padding-top: 8px;
      }
      .more-toggle {
        display: flex;
        align-items: center;
        gap: 4px;
        background: none;
        border: none;
        color: var(--primary-color);
        font-size: 0.85rem;
        font-weight: 600;
        cursor: pointer;
        padding: 4px 0;
      }
      .more-body {
        margin-top: 8px;
      }
      table.info {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.85rem;
      }
      table.info td {
        padding: 4px 0;
        vertical-align: top;
      }
      table.info .k {
        color: var(--secondary-text-color);
        white-space: nowrap;
        padding-right: 12px;
        width: 1%;
      }
      table.info .v {
        word-break: break-word;
      }
      table.info a {
        color: var(--primary-color);
      }
      .chips {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 10px;
      }
      .chip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        font-size: 0.75rem;
        padding: 3px 8px;
        border-radius: 999px;
        background: var(--secondary-background-color);
        color: var(--primary-text-color);
      }
      .chip ha-icon {
        --mdc-icon-size: 16px;
      }
      .spark-block {
        margin-top: 12px;
      }
      .spark-head {
        font-size: 0.75rem;
        font-weight: 600;
        color: var(--secondary-text-color);
        margin-bottom: 6px;
      }
      .spark-empty {
        font-size: 0.8rem;
        color: var(--secondary-text-color);
      }
      .spark-row {
        display: flex;
        align-items: center;
        gap: 8px;
        margin: 4px 0;
      }
      .spark-label {
        font-size: 0.75rem;
        color: var(--secondary-text-color);
        width: 92px;
        flex: 0 0 auto;
      }
      svg.spark {
        flex: 1 1 auto;
        height: 24px;
        width: 100%;
      }
      svg.spark polyline {
        fill: none;
        stroke-width: 1.5;
        vector-effect: non-scaling-stroke;
        stroke: var(--secondary-text-color);
      }
      svg.spark.up polyline {
        stroke: #c62828;
      }
      svg.spark.down polyline {
        stroke: #2e7d32;
      }
    `;
  }
}
customElements.define("fuelcompare-card", FuelCompareCard);

// ── Visual config editor ──────────────────────────────────────────────────────
class FuelCompareCardEditor extends LitElement {
  static get properties() {
    return { hass: {}, _config: {} };
  }

  setConfig(config) {
    this._config = config;
  }

  _schema() {
    // Every toggle is always offered, whatever the selected station supplies;
    // the editor notes that some depend on the provider's data.
    return [
      {
        name: "device",
        required: true,
        selector: { device: { integration: DOMAIN } },
      },
      { name: "title", selector: { text: {} } },
      {
        type: "grid",
        name: "",
        schema: EDITOR_TOGGLES.map((name) => ({ name, selector: { boolean: {} } })),
      },
    ];
  }

  _label(schema) {
    return (
      {
        device: cardText(this.hass, "ed_device"),
        title: cardText(this.hass, "ed_title"),
        show_movement: cardText(this.hass, "ed_show_movement"),
        show_history: cardText(this.hass, "ed_show_history"),
        show_status: cardText(this.hass, "ed_show_status"),
        details_expanded: cardText(this.hass, "ed_details_expanded"),
      }[schema.name] || schema.name
    );
  }

  render() {
    if (!this.hass || !this._config) return html``;
    return html`
      <ha-form
        .hass=${this.hass}
        .data=${this._config}
        .schema=${this._schema()}
        .computeLabel=${(s) => this._label(s)}
        @value-changed=${this._valueChanged}
      ></ha-form>
      <ha-alert alert-type="info">${cardText(this.hass, "ed_note")}</ha-alert>
    `;
  }

  _valueChanged(ev) {
    const config = { type: "custom:fuelcompare-card", ...ev.detail.value };
    this.dispatchEvent(
      new CustomEvent("config-changed", { detail: { config } })
    );
  }
}
customElements.define("fuelcompare-card-editor", FuelCompareCardEditor);
