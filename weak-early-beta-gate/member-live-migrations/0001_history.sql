-- Only for the dedicated live member store. Keep publication receipts after retirement.
CREATE TABLE private_projection_published (
  identity TEXT PRIMARY KEY NOT NULL,
  digest TEXT NOT NULL CHECK (length(digest)=64)
);
INSERT INTO private_projection_published (identity,digest)
  SELECT identity,digest FROM private_projection_ready WHERE singleton=1;

-- A failed CAS deliberately violates CHECK, aborting the entire D1 import.
CREATE TABLE private_projection_clock (
  singleton INTEGER PRIMARY KEY CHECK (singleton=1),
  epoch INTEGER NOT NULL CHECK (epoch BETWEEN 0 AND 9007199254740991),
  retiring INTEGER NOT NULL CHECK (retiring IN (0,1))
);
INSERT INTO private_projection_clock VALUES(1,0,0);

CREATE TRIGGER retention_ready_insert AFTER INSERT ON private_projection_ready
BEGIN
  INSERT INTO private_projection_published (identity,digest)
    SELECT NEW.identity,NEW.digest
    WHERE NOT EXISTS (SELECT 1 FROM private_projection_published
                      WHERE identity=NEW.identity AND digest=NEW.digest);
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_ready_update AFTER UPDATE ON private_projection_ready
BEGIN
  INSERT INTO private_projection_published (identity,digest)
    SELECT NEW.identity,NEW.digest
    WHERE NOT EXISTS (SELECT 1 FROM private_projection_published
                      WHERE identity=NEW.identity AND digest=NEW.digest);
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_ready_delete AFTER DELETE ON private_projection_ready
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_manifest_insert AFTER INSERT ON private_projection_manifest
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_manifest_update AFTER UPDATE ON private_projection_manifest
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_manifest_delete AFTER DELETE ON private_projection_manifest
WHEN (SELECT retiring FROM private_projection_clock WHERE singleton=1)=0
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

-- No counter write for normal staging. Inserts into an already published
-- family (including INSERT OR REPLACE), edits and out-of-band deletes invalidate
-- the snapshot. The guarded import bumps epoch once for all its own deletes.

CREATE TRIGGER retention_part_insert AFTER INSERT ON private_projection_part
WHEN EXISTS (SELECT 1 FROM private_projection_published
  WHERE identity=substr(NEW.identity,1,instr(NEW.identity||char(10),char(10))-1))
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_part_update AFTER UPDATE ON private_projection_part
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_part_delete AFTER DELETE ON private_projection_part
WHEN (SELECT retiring FROM private_projection_clock WHERE singleton=1)=0
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_fundamental_insert AFTER INSERT ON private_projection_fundamental
WHEN EXISTS (SELECT 1 FROM private_projection_published
  WHERE identity=substr(NEW.identity,1,instr(NEW.identity||char(10),char(10))-1))
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_fundamental_update AFTER UPDATE ON private_projection_fundamental
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER retention_fundamental_delete AFTER DELETE ON private_projection_fundamental
WHEN (SELECT retiring FROM private_projection_clock WHERE singleton=1)=0
BEGIN
  UPDATE private_projection_clock SET epoch=epoch+1 WHERE singleton=1;
END;
