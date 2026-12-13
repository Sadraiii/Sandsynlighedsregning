# TODO

- [x] OCR for scanned PDFs (`losn16_12_04.pdf`, old `pit*.pdf`): Tesseract, `text_method = 'ocr'`, `python -m dtu02405 ocr` (installer still has to ship `tesseract/`)
- [ ] Review queue UI for `parse_ok = 0` questions (eks18_8_16 Q28, exam18_12_19 Q27)
- [ ] Recognise the answer to losn30_5_16 Q24 or allow manual entry with provenance `manual`
- [ ] Parse `solles*.pdf` lesson solutions and link them to exam 16/12/2004 questions
- [x] Folder picker in Import (Tauri dialog plugin) instead of typing a path; plus drag and drop, preview, background jobs and indexing report
- [x] Package the backend as a sidecar executable (PyInstaller) so the app installs without Python
- [x] CI workflow: pytest, `npm run typecheck`, `npm test`, `cargo check`
- [x] Topic classification of questions (Phase 2, rule-based; see docs/research/classifier_validation.md)
- [ ] Review queue UI for flagged classifications (`GET /classify/review-queue`, `POST /questions/{id}/classification`)
- [ ] Exam statistics view in the desktop app (`GET /classify/stats`)
- [ ] Re-parse English papers whose shared problem text is missing (classifier borrows the Danish text)
