import { useAuth } from "../../context/AuthContext";
import DailyAttendance from "../../components/admin/DailyAttendance";
import { button } from "../../components/admin/ConsoleUI";
import { Link } from "react-router-dom";
export default function StaffAttendancePage() {
  const { logout, user } = useAuth();
  return <main className="min-h-screen bg-neutral-950 px-4 py-8 text-neutral-200"><div className="mx-auto max-w-5xl space-y-6"><header className="flex items-center justify-between gap-4"><div><p className="text-sm text-amber-300">Staff workspace</p><h1 className="mt-2 text-2xl font-semibold text-white">Attendance approval</h1></div><div className="flex flex-wrap items-center gap-2">{user?.role === "ORGANIZER" && <Link to="/organizer" className={button}>My events</Link>}<button className={button} onClick={() => void logout()}>Sign out</button></div></header><DailyAttendance /></div></main>;
}
