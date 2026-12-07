import { BrowserRouter, Routes, Route } from "react-router-dom";
import NavBar from "./components/NavBar";
import SyncStatus from "./components/SyncStatus";
import ThemeToggle from "./components/ThemeToggle";
import Dashboard from "./pages/Dashboard";
import Survey from "./pages/Survey";
import History from "./pages/History";
import Data from "./pages/Data";
import Sport from "./pages/Sport";
import Analysis from "./pages/Analysis";
import Sleep from "./pages/Sleep";
import Environment from "./pages/Environment";

export default function App() {
  return (
    <BrowserRouter>
      <div className="app">
        <ThemeToggle />
        <SyncStatus />
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/survey" element={<Survey />} />
          <Route path="/history" element={<History />} />
          <Route path="/data" element={<Data />} />
          <Route path="/sport" element={<Sport />} />
          <Route path="/analysis" element={<Analysis />} />
          <Route path="/sleep" element={<Sleep />} />
          <Route path="/environment" element={<Environment />} />
        </Routes>
        <NavBar />
      </div>
    </BrowserRouter>
  );
}
