import Navbar from "@/components/Navbar";
import Image from "next/image";

const SOLAR_PANEL_VOLTAGES = ["3.09", "3.09"];
const LIFEPO4_VOLTAGES = ["3.09", "3.09"];

function VoltageCircle({ voltage, color }: { voltage: string; color: string }) {
  return (
    <div
      className={`w-20 h-20 ${color} rounded-full flex items-center justify-center text-white text-base font-bold shadow-lg`}
    >
      {voltage} V
    </div>
  );
}

function ImageCard({ title, src, alt }: { title: string; src: string; alt: string }) {
  return (
    <div className="bg-[#1a2d4a] rounded-xl overflow-hidden shadow-xl flex-1 basis-0 min-w-[200px] max-w-xs md:max-w-none">
      <div className="text-base font-semibold text-gray-400 p-3 border-b border-[#2f3f60] text-center">{title}</div>
      <div className="p-4 flex justify-center items-center h-40">
        <Image src={src} alt={alt} width={300} height={200} className="w-full h-full object-contain" />
      </div>
    </div>
  );
}

export default function HomePage() {
  return (
    <div className="min-h-screen flex flex-col bg-[#0f1c35] text-white">
      <Navbar />

      <div className="flex flex-col lg:flex-row justify-between items-start gap-16 px-6 md:px-12 py-20 flex-grow">
        <div className="flex flex-col gap-10 flex-1 w-full">
          <div className="bg-[#1a2d4a] rounded-2xl overflow-hidden shadow-lg h-[400px]">
            <Image
              src="/PVDX_screen.png"
              alt="Satellite Display"
              width={800}
              height={400}
              className="w-full h-full object-contain p-4"
            />
          </div>

          <div>
            <h2 className="text-4xl font-extrabold mb-4">Our Mission</h2>
            <p className="text-xl text-gray-300 max-w-xl leading-relaxed">
              Our primary mission is to prove the accessibility of space to
              people of all backgrounds, making satellite technology and data available to everyone.
            </p>
          </div>
        </div>

        <div className="flex flex-col gap-8 flex-1 w-full">
          <div className="bg-[#2f3f60] rounded-2xl p-8 shadow-2xl w-full">
            <h3 className="text-2xl font-bold">Last Transmission Status</h3>
            <p className="text-sm text-gray-300 mt-2">Received: 8 months ago</p>
            <p className="text-lg text-red-400 font-semibold mt-1">
              Current State:{" "}
              <span className="font-extrabold text-red-200">LOW POWER MODE</span>
            </p>

            <div className="mt-6 grid grid-cols-2 gap-4">
              <div className="bg-[#415a8a] rounded-xl p-4 flex flex-col items-center">
                <p className="font-medium text-lg mb-2">Solar Panel Array</p>
                <div className="flex flex-wrap justify-center gap-3">
                  {SOLAR_PANEL_VOLTAGES.map((v, i) => (
                    <VoltageCircle key={i} voltage={v} color="bg-[#e6a532]" />
                  ))}
                </div>
              </div>

              <div className="bg-[#415a8a] rounded-xl p-4 flex flex-col items-center">
                <p className="font-medium text-lg mb-2">LiFePO₄ Batteries</p>
                <div className="flex flex-wrap justify-center gap-3">
                  {LIFEPO4_VOLTAGES.map((v, i) => (
                    <VoltageCircle key={i} voltage={v} color="bg-[#7b5ae0]" />
                  ))}
                </div>
              </div>
            </div>
          </div>

          <div className="flex gap-6 flex-wrap justify-center w-full">
            <ImageCard title="Global Map" src="/Map.png" alt="Map" />
            <ImageCard title="CAD Model" src="/CAD.png" alt="CAD Model" />
          </div>
        </div>
      </div>
    </div>
  );
}
