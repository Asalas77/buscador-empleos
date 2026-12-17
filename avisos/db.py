"""Almacenamiento en SQLite.

Un *canónico* es un aviso real; una *publicación* es cada vez que ese aviso aparece en un
portal. Los reposteos y los cruces entre portales quedan como varias publicaciones de un
mismo canónico.
"""

import sqlite3

ESQUEMA = """
CREATE TABLE IF NOT EXISTS canonicos (
    id          INTEGER PRIMARY KEY,
    titulo      TEXT NOT NULL,
    empresa     TEXT,
    ubicacion   TEXT,
    creado      TEXT NOT NULL,
    actualizado TEXT NOT NULL,
    posible_de  INTEGER REFERENCES canonicos(id),  -- zona gris: quizás es el mismo que otro
    reportado   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS publicaciones (
    id            INTEGER PRIMARY KEY,
    canonico_id   INTEGER NOT NULL REFERENCES canonicos(id),
    portal        TEXT NOT NULL,
    external_id   TEXT NOT NULL,
    url           TEXT NOT NULL,
    titulo        TEXT NOT NULL,
    empresa       TEXT,
    ubicacion     TEXT,
    sueldo        TEXT,
    sueldo_clp    INTEGER,
    descripcion   TEXT,
    publicado     TEXT,
    huella        TEXT NOT NULL,
    coincidencia  TEXT NOT NULL,  -- nuevo | huella | similar | posible
    puntaje       REAL,
    busqueda      TEXT,
    visto_primera TEXT NOT NULL,
    visto_ultima  TEXT NOT NULL,
    reportado     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (portal, external_id)
);
CREATE INDEX IF NOT EXISTS ix_publicaciones_huella ON publicaciones(huella);
CREATE INDEX IF NOT EXISTS ix_publicaciones_canonico ON publicaciones(canonico_id);

-- Cubetas MinHash/LSH: publicaciones que comparten una cubeta son candidatas a duplicado.
CREATE TABLE IF NOT EXISTS lsh (
    banda          INTEGER NOT NULL,
    clave          INTEGER NOT NULL,
    publicacion_id INTEGER NOT NULL,
    PRIMARY KEY (banda, clave, publicacion_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS corridas (
    id        INTEGER PRIMARY KEY,
    inicio    TEXT NOT NULL,
    fin       TEXT NOT NULL,
    busqueda  TEXT,
    portal    TEXT,
    leidos    INTEGER,
    nuevos    INTEGER,
    reposteos INTEGER,
    conocidos INTEGER,
    error     TEXT
);
"""


def conectar(ruta: str) -> sqlite3.Connection:
    conn = sqlite3.connect(ruta)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(ESQUEMA)
    return conn


def guardar_corrida(conn, inicio, fin, busqueda, portal, conteo, error):
    conn.execute(
        "INSERT INTO corridas (inicio, fin, busqueda, portal, leidos, nuevos, reposteos, conocidos, error)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            inicio, fin, busqueda, portal, conteo["leidos"], conteo["nuevo"] + conteo["posible"],
            conteo["huella"] + conteo["similar"], conteo["conocido"], error,
        ),
    )
