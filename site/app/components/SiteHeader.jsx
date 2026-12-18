
import { useContext } from "react";
import {OpenProtGlobalContext} from "../../main.jsx";

export default ({}) => {

    const {globalState} = useContext(OpenProtGlobalContext)

    const ulClass = "font-medium flex flex-col p-4 md:p-0 mt-4  md:flex-row md:space-x-8 md:mt-0 "

    const TopNavItem = ({label, href}) =>
        <li>
            <a className="block py-2 pl-3 pr-4 rounded md:hover:bg-transparent md:border-0 md:hover:text-blue-700 md:p-0 text-white"
                href={href}>
                {label}
            </a>
        </li>

    const ApiUnavailableBanner = () =>
        <div className="bg-amber-500 text-center text-sm text-white">
            <span className="inline-block px-4 py-2">
                Search and download functions not available, come back later
            </span>
        </div>

    return <>
    <nav className="sticky top-0 z-50 bg-gradient-to-r from-blue-800 to-cyan-500">
        <div className="max-w-screen-xl flex flex-wrap items-center justify-between mx-auto p-2">
            <a href="/" className="flex items-center">
                <img src="/img/logo_white.png" className="h-12 mr-3"/>
            </a>
            <div className="hidden w-full md:block md:w-auto">
                <ul className={ulClass}>
                    <TopNavItem label="Search" href={"/proteins/HS"}/>
                    <TopNavItem label="Downloads" href={"/downloads"}/>
                    <TopNavItem label="Documentation" href={"/documentation"}/>
                    <TopNavItem label="Contact" href={"/contact"}/>
                </ul>
            </div>
        </div>
    </nav>
    {!globalState.apiHealthy && <ApiUnavailableBanner/>}
    </>
}
