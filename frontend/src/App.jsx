import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, RequireAuth } from "./auth.jsx";
import Layout from "./components/Layout.jsx";
import { LangProvider } from "./i18n.jsx";
import CandidateDetail from "./pages/CandidateDetail.jsx";
import Candidates from "./pages/Candidates.jsx";
import AuditLog from "./pages/AuditLog.jsx";
import IePanel from "./pages/IePanel.jsx";
import Login from "./pages/Login.jsx";
import NewCandidate from "./pages/NewCandidate.jsx";
import Trial from "./pages/Trial.jsx";
import TrialSession from "./pages/TrialSession.jsx";

export default function App() {
  return (
    <LangProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route element={<RequireAuth><Layout /></RequireAuth>}>
              <Route index element={<Candidates />} />
              <Route path="candidates/:id" element={<CandidateDetail />} />
              <Route path="new" element={<RequireAuth roles={["hr_reviewer"]}><NewCandidate /></RequireAuth>} />
              <Route path="ie" element={<RequireAuth roles={["ie_admin"]}><IePanel /></RequireAuth>} />
              <Route path="trial" element={<RequireAuth roles={["hr_reviewer"]}><Trial /></RequireAuth>} />
              <Route path="trial/:id" element={<RequireAuth roles={["hr_reviewer"]}><TrialSession /></RequireAuth>} />
              <Route path="audit" element={<AuditLog />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </LangProvider>
  );
}
