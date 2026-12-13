import { NavLink, Route, Routes } from "react-router-dom";
import StatusBar from "./components/StatusBar";
import DocumentPage from "./pages/DocumentPage";
import ExamSimPage from "./pages/ExamSimPage";
import ExamsPage from "./pages/ExamsPage";
import FlashcardsPage from "./pages/FlashcardsPage";
import ImportPage from "./pages/ImportPage";
import LibraryPage from "./pages/LibraryPage";
import PracticePage from "./pages/PracticePage";
import ProgressPage from "./pages/ProgressPage";
import QuestionPage from "./pages/QuestionPage";
import ReadinessPage from "./pages/ReadinessPage";
import SearchPage from "./pages/SearchPage";

const NAV = [
  { to: "/", label: "Search" },
  { to: "/exams", label: "Exam archive" },
  { to: "/practice", label: "Practice" },
  { to: "/flashcards", label: "Flashcards" },
  { to: "/exam-sim", label: "Exam simulator" },
  { to: "/progress", label: "Progress" },
  { to: "/library", label: "Library" },
  { to: "/import", label: "Import" },
  { to: "/readiness", label: "Readiness" },
];

export default function App() {
  return (
    <div className="mx-auto max-w-5xl p-4">
      <header className="mb-4 flex flex-wrap items-center gap-4 border-b border-slate-200 pb-3">
        <span className="font-semibold">02405 Sandsynlighedsregning</span>
        <nav className="flex gap-3 text-sm">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) => (isActive ? "font-semibold text-sky-800" : "text-slate-600 hover:text-slate-900")}
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
        <span className="ml-auto">
          <StatusBar />
        </span>
      </header>
      <Routes>
        <Route path="/" element={<SearchPage />} />
        <Route path="/exams" element={<ExamsPage />} />
        <Route path="/library" element={<LibraryPage />} />
        <Route path="/library/:id" element={<DocumentPage />} />
        <Route path="/question/:id" element={<QuestionPage />} />
        <Route path="/import" element={<ImportPage />} />
        <Route path="/practice" element={<PracticePage />} />
        <Route path="/flashcards" element={<FlashcardsPage />} />
        <Route path="/exam-sim/*" element={<ExamSimPage />} />
        <Route path="/progress" element={<ProgressPage />} />
        <Route path="/readiness" element={<ReadinessPage />} />
      </Routes>
    </div>
  );
}
