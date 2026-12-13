-- Schema version 4: learning mode tables (attempt, flashcard, flashcard_review,
-- exam_session, exam_session_question). They are defined in schema.sql, which
-- migrate() re-applies on every upgrade, so this step only records the version.
-- It exists so that libraries already at version 3 (classification without
-- learning mode) pick up the learning tables.
SELECT 1;
