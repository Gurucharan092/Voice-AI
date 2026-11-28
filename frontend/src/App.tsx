import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom';
import EmtPage from './pages/Emt';
import ErPage from './pages/Er';

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/er" replace />} />
        <Route path="/emt" element={<EmtPage />} />
        <Route path="/er" element={<ErPage />} />
        <Route
          path="*"
          element={
            <div className="min-h-screen flex flex-col items-center justify-center gap-4 bg-slate-950 text-slate-100 p-6">
              <h1 className="text-2xl font-bold">GoldenHour Voice</h1>
              <div className="flex gap-4">
                <Link className="px-4 py-2 rounded-lg bg-amber-500 text-slate-950 font-semibold" to="/emt">
                  EMT Phone (/emt)
                </Link>
                <Link className="px-4 py-2 rounded-lg bg-sky-500 text-slate-950 font-semibold" to="/er">
                  ER Board (/er)
                </Link>
              </div>
            </div>
          }
        />
      </Routes>
    </BrowserRouter>
  );
}

