import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { PageHeader } from "./components/ui";
import CompaniesPage from "./pages/CompaniesPage";
import JobDetailPage from "./pages/JobDetailPage";
import JobsPage from "./pages/JobsPage";
import PlaceholderPage from "./pages/PlaceholderPage";
import ResumePage from "./pages/ResumePage";
import SavedPage from "./pages/SavedPage";
import RunDetailPage from "./pages/RunDetailPage";
import RunsPage from "./pages/RunsPage";
import SettingsPage from "./pages/SettingsPage";
import TodayPage from "./pages/TodayPage";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<TodayPage />} />
        <Route path="saved" element={<SavedPage />} />
        <Route path="jobs" element={<JobsPage />} />
        <Route path="jobs/:id" element={<JobDetailPage />} />
        <Route
          path="tracker"
          element={
            <PlaceholderPage
              name="Tracker"
              summary="Track each application from saved to offer."
              phase={4}
            />
          }
        />
        <Route path="companies" element={<CompaniesPage />} />
        <Route
          path="analytics"
          element={
            <PlaceholderPage
              name="Analytics"
              summary="What is working in your search, shown as simple charts."
              phase={5}
            />
          }
        />
        <Route
          path="coach"
          element={
            <PlaceholderPage
              name="Coach"
              summary="Interview practice and feedback."
              phase={6}
            />
          }
        />
        <Route path="resume" element={<ResumePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="runs" element={<RunsPage />} />
        <Route path="runs/:id" element={<RunDetailPage />} />
        <Route
          path="*"
          element={
            <section>
              <PageHeader title="Page not found" />
              <p className="placeholder-summary">Use the menu to pick a page.</p>
            </section>
          }
        />
      </Route>
    </Routes>
  );
}
