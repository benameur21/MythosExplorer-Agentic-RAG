-- =============================================================================
-- MythosExplorer — Seed Data (Greek, Egyptian, Norse Mythologies)
-- Consistent with the primary-source PDF corpus in data/documents/
-- =============================================================================
PRAGMA foreign_keys = ON;

-- 1. Civilizations (3 rows)
INSERT INTO civilizations (name, region, era, primary_source, description) VALUES
(
    'Greek',
    'Eastern Mediterranean / Aegean',
    'c. 8th century BCE (Archaic period)',
    'hesiod_theogony.pdf',
    'Ancient Greek mythological tradition centered on the Olympian gods, Titans, and primordial cosmic entities recorded in Hesiod''s Theogony.'
),
(
    'Egyptian',
    'Nile Valley, North Africa',
    'c. 3000 BCE – 2nd century CE',
    'plutarch_isis_osiris_excerpt.pdf; budge_book_of_the_dead_excerpt.pdf',
    'Ancient Egyptian funerary and royal mythology documented in the Book of the Dead (Papyrus of Ani) and later Greek accounts by Plutarch.'
),
(
    'Norse',
    'Scandinavia / Iceland',
    'c. 9th – 13th century CE',
    'snorri_prose_edda_excerpt.pdf; poetic_edda_voluspa_excerpt.pdf',
    'Old Norse mythological tradition of the Aesir and Vanir preserved in the Poetic Edda (Voluspa) and Snorri Sturluson''s Prose Edda.'
);

-- 2. Deities (21 rows across 3 civilizations)
-- Parent links are applied via UPDATE statements below so self-FK subqueries always resolve.
-- Greek (7)
INSERT INTO deities (name, civilization_id, domain, role, symbol, alignment_note) VALUES
('Chaos',   (SELECT id FROM civilizations WHERE name = 'Greek'), 'Primordial Void',      'First primordial entity before earth and sky',            'Void / Abyss',         'Primordial'),
('Gaia',    (SELECT id FROM civilizations WHERE name = 'Greek'), 'Earth',                'Primordial mother of the Earth, Titans, and sky',         'Earth / Mountain',     'Primordial'),
('Uranus',  (SELECT id FROM civilizations WHERE name = 'Greek'), 'Sky',                  'Primordial sky god, father of the Titans',                'Starry Sky',           'Primordial'),
('Cronus',  (SELECT id FROM civilizations WHERE name = 'Greek'), 'Time / Harvest',       'Leader of the Titans who overthrew Uranus',               'Sickle',               'Titan'),
('Zeus',    (SELECT id FROM civilizations WHERE name = 'Greek'), 'Sky / Thunder / Law',  'King of the Olympians, victor over the Titans & Typhoeus','Thunderbolt / Eagle',  'Olympian'),
('Typhoeus',(SELECT id FROM civilizations WHERE name = 'Greek'), 'Storm / Chaos Monster','Monstrous hundred-headed dragon defeated by Zeus',        'Serpent / Fire',       'Monster'),
('Athena',  (SELECT id FROM civilizations WHERE name = 'Greek'), 'Wisdom / Strategy',    'Goddess born from Zeus''s head',                         'Owl / Aegis',          'Olympian');

-- Egyptian (7)
INSERT INTO deities (name, civilization_id, domain, role, symbol, alignment_note) VALUES
('Ra',      (SELECT id FROM civilizations WHERE name = 'Egyptian'), 'Sun / Creation',       'Supreme solar deity sailing across the sky',         'Solar Disk',           'Creator'),
('Geb',     (SELECT id FROM civilizations WHERE name = 'Egyptian'), 'Earth',                'God of the earth, father of Osiris, Isis, and Seth', 'Goose / Earth',        'Ennead'),
('Osiris',  (SELECT id FROM civilizations WHERE name = 'Egyptian'), 'Underworld / Rebirth', 'Murdered and resurrected king of the dead',          'Crook and Flail',      'Ennead'),
('Isis',    (SELECT id FROM civilizations WHERE name = 'Egyptian'), 'Magic / Motherhood',   'Devoted wife of Osiris who restored him',            'Throne / Wings',       'Ennead'),
('Seth',    (SELECT id FROM civilizations WHERE name = 'Egyptian'), 'Chaos / Storms / Desert','Rival brother who killed and dismembered Osiris',  'Was-scepter / Typhon', 'Ennead / Chaos'),
('Horus',   (SELECT id FROM civilizations WHERE name = 'Egyptian'), 'Kingship / Sky',       'Son of Isis and Osiris who avenged his father',      'Falcon / Eye of Horus','Royal'),
('Anubis',  (SELECT id FROM civilizations WHERE name = 'Egyptian'), 'Mummification / Dead', 'Jackal-headed guide of souls in the afterlife',      'Jackal / Scales',      'Funerary');

-- Norse (7)
INSERT INTO deities (name, civilization_id, domain, role, symbol, alignment_note) VALUES
('Ymir',        (SELECT id FROM civilizations WHERE name = 'Norse'), 'Primordial Frost',     'Primordial giant whose body formed the world',          'Ice / Giant',            'Primordial Giant'),
('Odin',        (SELECT id FROM civilizations WHERE name = 'Norse'), 'Wisdom / War / Magic', 'Allfather and chief of the Aesir gods',                 'Spear Gungnir / Ravens', 'Aesir'),
('Thor',        (SELECT id FROM civilizations WHERE name = 'Norse'), 'Thunder / Protection', 'Champion of the Aesir against giants and serpents',     'Hammer Mjollnir',        'Aesir'),
('Loki',        (SELECT id FROM civilizations WHERE name = 'Norse'), 'Trickery / Fire',      'Shape-shifting trickster tied to Ragnarok',             'Flames / Serpent',       'Jotun / Aesir'),
('Fenrir',      (SELECT id FROM civilizations WHERE name = 'Norse'), 'Destruction / Wolf',   'Monstrous wolf bound by the gods until Ragnarok',       'Chains / Wolf',          'Monster'),
('Jormungandr', (SELECT id FROM civilizations WHERE name = 'Norse'), 'World Serpent / Sea',  'Midgard Serpent encircling the earth, rival of Thor',   'Coiled Serpent',         'Monster'),
('Baldr',       (SELECT id FROM civilizations WHERE name = 'Norse'), 'Light / Peace',        'Beloved god whose death heralds Ragnarok',              'Sunbeam / Mistletoe',    'Aesir');

-- Populate self-referencing parent_deity_id links cleanly after all rows exist
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Chaos')  WHERE name = 'Gaia';
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Gaia')   WHERE name IN ('Uranus', 'Typhoeus');
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Uranus') WHERE name = 'Cronus';
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Cronus') WHERE name = 'Zeus';
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Zeus')   WHERE name = 'Athena';

UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Ra')     WHERE name = 'Geb';
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Geb')    WHERE name IN ('Osiris', 'Isis', 'Seth');
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Osiris') WHERE name IN ('Horus', 'Anubis');

UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Odin')   WHERE name IN ('Thor', 'Baldr');
UPDATE deities SET parent_deity_id = (SELECT id FROM deities WHERE name = 'Loki')   WHERE name IN ('Fenrir', 'Jormungandr');

-- 3. Myths & Legends (15 rows across 3 civilizations)
INSERT INTO myths (title, civilization_id, primary_deity_id, theme, estimated_period, summary, primary_source) VALUES
-- Greek (5)
('Birth of the Cosmos from Chaos', (SELECT id FROM civilizations WHERE name = 'Greek'), (SELECT id FROM deities WHERE name = 'Chaos'), 'Creation', 'c. 700 BCE',
 'In Hesiod''s Theogony, Chaos comes into being first, followed by Gaia (Earth), Tartarus, and Eros, initiating the genealogy of gods.', 'hesiod_theogony.pdf'),
('Separation of Gaia and Uranus', (SELECT id FROM civilizations WHERE name = 'Greek'), (SELECT id FROM deities WHERE name = 'Cronus'), 'Succession', 'c. 700 BCE',
 'Uranus hides his children inside Gaia until Cronus uses an adamantine sickle to overthrow him and rule with the Titans.', 'hesiod_theogony.pdf'),
('The Titanomachy', (SELECT id FROM civilizations WHERE name = 'Greek'), (SELECT id FROM deities WHERE name = 'Zeus'), 'Cosmic War', 'c. 700 BCE',
 'Zeus leads the Olympians in a ten-year war against Cronus and the Titans, freeing the Hundred-Handers and casting the Titans into Tartarus.', 'hesiod_theogony.pdf'),
('Battle of Zeus and Typhoeus', (SELECT id FROM civilizations WHERE name = 'Greek'), (SELECT id FROM deities WHERE name = 'Typhoeus'), 'Chaos Monster', 'c. 700 BCE',
 'Gaia births the monstrous dragon Typhoeus to challenge Zeus; Zeus defeats the fire-breathing beast with thunderbolts and casts him down.', 'hesiod_theogony.pdf'),
('Birth of Athena', (SELECT id FROM civilizations WHERE name = 'Greek'), (SELECT id FROM deities WHERE name = 'Athena'), 'Wisdom', 'c. 700 BCE',
 'After swallowing Metis, Zeus brings forth Athena fully formed from his own head.', 'hesiod_theogony.pdf'),

-- Egyptian (5)
('Death and Dismemberment of Osiris', (SELECT id FROM civilizations WHERE name = 'Egyptian'), (SELECT id FROM deities WHERE name = 'Osiris'), 'Death & Rebirth', 'c. 100 CE (Plutarch)',
 'Plutarch recounts how Typhon (Seth) traps Osiris in a chest, casts him into the Nile, and later scatters his body across Egypt.', 'plutarch_isis_osiris_excerpt.pdf'),
('Quest and Restoration by Isis', (SELECT id FROM civilizations WHERE name = 'Egyptian'), (SELECT id FROM deities WHERE name = 'Isis'), 'Devotion & Magic', 'c. 100 CE (Plutarch)',
 'Isis searches tirelessly for Osiris''s coffin and remains, recovering them from Byblos and restoring her husband through devotion and ritual.', 'plutarch_isis_osiris_excerpt.pdf'),
('Contest of Horus and Seth', (SELECT id FROM civilizations WHERE name = 'Egyptian'), (SELECT id FROM deities WHERE name = 'Horus'), 'Succession', 'c. 100 CE (Plutarch)',
 'Horus confronts Seth (Typhon) to avenge Osiris and restore rightful order and kingship over Egypt.', 'plutarch_isis_osiris_excerpt.pdf'),
('Journey of the Soul in the Papyrus of Ani', (SELECT id FROM civilizations WHERE name = 'Egyptian'), (SELECT id FROM deities WHERE name = 'Anubis'), 'Afterlife', 'c. 1250 BCE (trans. 1895)',
 'Budge presents the early chapters of the Book of the Dead, describing hymns to Ra, funerary spells, and the deceased''s passage to the underworld.', 'budge_book_of_the_dead_excerpt.pdf'),
('Solar Hymn of Ra', (SELECT id FROM civilizations WHERE name = 'Egyptian'), (SELECT id FROM deities WHERE name = 'Ra'), 'Creation', 'c. 1250 BCE (trans. 1895)',
 'Opening invocations in the Book of the Dead praise Ra rising in the eastern horizon and illuminating the realm of the dead.', 'budge_book_of_the_dead_excerpt.pdf'),

-- Norse (5)
('Creation from Ymir and Ginnungagap', (SELECT id FROM civilizations WHERE name = 'Norse'), (SELECT id FROM deities WHERE name = 'Ymir'), 'Creation', 'c. 1220 CE (Prose Edda)',
 'From the meeting of fire (Muspelheim) and ice (Niflheim) emerges the primordial giant Ymir; Odin and his brothers later fashion the earth, sea, and sky from Ymir''s body.', 'snorri_prose_edda_excerpt.pdf'),
('Yggdrasil and the Three Roots', (SELECT id FROM civilizations WHERE name = 'Norse'), (SELECT id FROM deities WHERE name = 'Odin'), 'Cosmology', 'c. 1220 CE (Prose Edda)',
 'The great ash tree Yggdrasil binds the worlds together with three roots reaching toward the Aesir, the frost giants, and Niflheim.', 'snorri_prose_edda_excerpt.pdf'),
('The Binding of Fenrir', (SELECT id FROM civilizations WHERE name = 'Norse'), (SELECT id FROM deities WHERE name = 'Fenrir'), 'Chaos Monster', 'c. 1220 CE (Prose Edda)',
 'Fearing the monstrous wolf Fenrir, the Aesir bind him with the magical ribbon Gleipnir until the coming of Ragnarok.', 'snorri_prose_edda_excerpt.pdf'),
('The Volva''s Prophecy of Ragnarok', (SELECT id FROM civilizations WHERE name = 'Norse'), (SELECT id FROM deities WHERE name = 'Odin'), 'Apocalypse & Rebirth', 'c. 10th c. CE (Poetic Edda)',
 'In Voluspa, the seeress foretells the twilight of the gods: cosmic battles between the Aesir, Fenrir, and the Midgard Serpent, followed by a renewed earth.', 'poetic_edda_voluspa_excerpt.pdf'),
('Thor and the Midgard Serpent', (SELECT id FROM civilizations WHERE name = 'Norse'), (SELECT id FROM deities WHERE name = 'Thor'), 'Chaos Monster', 'c. 10th c. CE (Poetic Edda)',
 'During Ragnarok, Thor battles the massive sea serpent Jormungandr, slaying the monster before collapsing from its venom.', 'poetic_edda_voluspa_excerpt.pdf');
