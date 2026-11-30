import { Navigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import PublicNavBar from "../navigation/PublicNavBar";
import Footer from "../navigation/Footer";
import SupportChat from "../ui/SupportChat";
import PageTransition from "../feedback/PageTransition";



export default function PublicLayout() {
    const { user } = useAuth();
    
    if (user?.role === "ADMIN") {
        return <Navigate to="/admin" replace />;
    }

    if (user?.role === "ORGANIZER") {
        return <Navigate to="/organizer" replace />;
    }

    if (user?.role === "STAFF") {
        return <Navigate to="/staff/attendance" replace />;
    }

    // Student navigation belongs exclusively to the protected student shell.
    // This prevents QR/profile controls from appearing on public and auth pages.
    if (user) {
        return <Navigate to="/dashboard" replace />;
    }

    return (
        <>
            <PublicNavBar />

            <a href="#main-content" className="skip-link">Skip to content</a>
            <main id="main-content" tabIndex={-1}>
                <PageTransition />
            </main>

            <Footer />
            <SupportChat />
        </>
    );
}
