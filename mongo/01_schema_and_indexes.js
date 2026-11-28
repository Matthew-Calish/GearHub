// Skrypt referencyjny mongosh: walidacja $jsonSchema oraz indeksy GearHub
// Uruchomienie: mongosh "mongodb://gearhub:gearhub_secret@localhost:27017/gearhub?authSource=admin" mongo/01_schema_and_indexes.js

const produktySchema = {
  $jsonSchema: {
    bsonType: "object",
    required: [
      "sql_id",
      "nazwa",
      "kategoria_kod",
      "czy_akcesorium",
      "opis",
      "parametry",
      "warianty",
      "zdjecia"
    ],
    properties: {
      sql_id: { bsonType: ["int", "long"], minimum: 1 },
      nazwa: { bsonType: "string", minLength: 2 },
      kategoria_kod: { enum: ["rowery", "narty", "namioty", "kajaki", "akcesoria"] },
      czy_akcesorium: { bsonType: "bool" },
      opis: { bsonType: "string", minLength: 5 },
      parametry: { bsonType: "object", minProperties: 1 },
      warianty: {
        bsonType: "array",
        minItems: 1,
        items: {
          bsonType: "object",
          required: ["rozmiar", "kolor"],
          properties: {
            rozmiar: { bsonType: "string", minLength: 1 },
            kolor: { bsonType: "string", minLength: 1 }
          }
        }
      },
      zdjecia: {
        bsonType: "array",
        minItems: 1,
        items: { bsonType: "string", minLength: 1 }
      }
    }
  }
};

if (!db.getCollectionNames().includes("produkty")) {
  db.createCollection("produkty", {
    validator: produktySchema,
    validationLevel: "strict",
    validationAction: "error"
  });
} else {
  db.runCommand({
    collMod: "produkty",
    validator: produktySchema,
    validationLevel: "strict",
    validationAction: "error"
  });
}

if (!db.getCollectionNames().includes("opinie")) {
  db.createCollection("opinie");
}
if (!db.getCollectionNames().includes("zdarzenia")) {
  db.createCollection("zdarzenia");
}

// Indeksy na kolekcji produkty (unikalny sql_id, złożony, tekstowy)
db.produkty.createIndex({ sql_id: 1 }, { name: "idx_produkty_sql_id_unique", unique: true });
db.produkty.createIndex(
  { kategoria_kod: 1, czy_akcesorium: 1 },
  { name: "idx_produkty_kategoria_akcesorium" }
);
db.produkty.createIndex(
  { nazwa: "text", opis: "text", kategoria_kod: "text" },
  {
    name: "idx_produkty_text",
    default_language: "none",
    weights: { nazwa: 10, kategoria_kod: 5, opis: 2 }
  }
);

// Indeksy na kolekcji opinie
db.opinie.createIndex({ opinia_id: 1 }, { name: "idx_opinie_id_unique", unique: true });
db.opinie.createIndex({ produkt_id: 1, data: -1 }, { name: "idx_opinie_produkt_data" });
db.opinie.createIndex({ synced_neo4j: 1 }, { name: "idx_opinie_synced_neo4j" });

// Indeksy na kolekcji zdarzenia (w tym TTL 90 dni na BSON Date timestamp)
db.zdarzenia.createIndex(
  { timestamp: 1 },
  { name: "idx_zdarzenia_ttl_90d", expireAfterSeconds: 7776000 }
);
db.zdarzenia.createIndex(
  { kategoria_kod: 1, typ: 1, timestamp: -1 },
  { name: "idx_zdarzenia_kategoria_typ_ts" }
);
db.zdarzenia.createIndex(
  { typ: 1, timestamp: -1 },
  { name: "idx_zdarzenia_typ_ts" }
);
db.zdarzenia.createIndex(
  { klient_id: 1, timestamp: -1 },
  { name: "idx_zdarzenia_klient_ts" }
);
db.zdarzenia.createIndex(
  { outbox_event_id: 1 },
  {
    name: "idx_zdarzenia_outbox_unique",
    unique: true,
    partialFilterExpression: { outbox_event_id: { $exists: true } }
  }
);
db.zdarzenia.createIndex(
  { seed_id: 1 },
  {
    name: "idx_zdarzenia_seed_unique",
    unique: true,
    partialFilterExpression: { seed_id: { $exists: true } }
  }
);
