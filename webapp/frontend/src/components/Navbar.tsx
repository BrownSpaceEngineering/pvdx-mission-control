import Image from "next/image";
import Link from "next/link";

const NAV_LINKS = [
    { href: "/", label: "Home" },
    { href: "/pvdx", label: "PVDX" },
    { href: "/learn", label: "Learn" },
    { href: "/about", label: "About" },
    { href: "/team", label: "Team" },
];

export default function Navbar() {
    return (
        <nav className="w-full bg-[#2F3F60] px-4 md:px-8 py-4 flex flex-wrap items-center justify-between gap-4">
            <Link href="/">
                <Image src="/bse-logo-light.png" alt="BSE Logo" width={140} height={56} priority />
            </Link>

            <div className="flex items-center gap-6 md:gap-12">
                {NAV_LINKS.map(({ href, label }) => (
                    <Link
                        key={href}
                        href={href}
                        className="text-white hover:text-gray-300 transition-colors font-semibold text-lg md:text-xl"
                    >
                        {label}
                    </Link>
                ))}
            </div>
        </nav>
    );
}
