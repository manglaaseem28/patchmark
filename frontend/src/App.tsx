import { Route, Routes } from "react-router";
import { Layout } from "./components/Layout";
import { Empty, PageHeader } from "./components/Page";
import { BenchmarkPage } from "./pages/Benchmark";
import { BenchmarksPage } from "./pages/Benchmarks";
import { ComparisonPage } from "./pages/Comparison";
import { ComparisonsPage } from "./pages/Comparisons";
import { ModelsPage } from "./pages/Models";
import { NewBenchmarkPage } from "./pages/NewBenchmark";
import { OverviewPage } from "./pages/Overview";
import { RunPage } from "./pages/Run";
import { SystemPage } from "./pages/System";
import { TaskPage } from "./pages/Task";
import { TasksPage } from "./pages/Tasks";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="benchmarks" element={<BenchmarksPage />} />
        <Route path="benchmarks/new" element={<NewBenchmarkPage />} />
        <Route path="benchmarks/:id" element={<BenchmarkPage />} />
        <Route path="runs/:id" element={<RunPage />} />
        <Route path="compare" element={<ComparisonsPage />} />
        <Route path="compare/:id" element={<ComparisonPage />} />
        <Route path="tasks" element={<TasksPage />} />
        <Route path="tasks/:id" element={<TaskPage />} />
        <Route path="models" element={<ModelsPage />} />
        <Route path="system" element={<SystemPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function NotFound() {
  return (
    <>
      <PageHeader title="Page not found" />
      <Empty>There is nothing at this address. Use the menu to go on.</Empty>
    </>
  );
}
