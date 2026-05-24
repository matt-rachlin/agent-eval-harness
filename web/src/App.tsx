import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Traces from "./pages/Traces";
import TraceDetail from "./pages/TraceDetail";
import Evals from "./pages/Evals";
import Regressions from "./pages/Regressions";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/traces" replace />} />
        <Route path="/traces" element={<Traces />} />
        <Route path="/traces/:trace_id" element={<TraceDetail />} />
        <Route path="/evals" element={<Evals />} />
        <Route path="/evals/:eval_name" element={<Evals />} />
        <Route path="/regressions" element={<Regressions />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function NotFound() {
  return (
    <div className="py-24 text-center">
      <h1 className="text-2xl font-semibold">404</h1>
      <p className="mt-2 text-zinc-500">Page not found.</p>
    </div>
  );
}
