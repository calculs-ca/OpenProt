import { useContext } from "react";
import SiteHeader from "./SiteHeader.jsx";
import SiteFooter from "./SiteFooter.jsx";
import {OpenProtGlobalContext} from "../../main.jsx";

export default ({sidebarItems, sidebarPanel, requiresApi, children}) => {

    const {globalState} = useContext(OpenProtGlobalContext)

    const ApiUnavailableMessage = () =>
        <div className="text-lg text-gray-700 mt-10 mx-auto">
            This page is temporarily unavailable, please come back later.
        </div>

    return <div className="flex flex-col h-screen justify-between">
    <SiteHeader/>
    <aside className="fixed top-0 left-0 z-40 w-64 h-screen transition-transform -translate-x-full sm:translate-x-0" style={{marginTop: 50}}>
        <div className="h-full px-3 py-4 overflow-y-auto">
            {
                    sidebarPanel && sidebarPanel
            }
            {
                sidebarItems && <ul className="space-y-2 font-medium">
                {
                    sidebarItems.map((item, idx) =>
                        <li key={`k-${idx}`}>
                        <a href="#"
                           className="flex items-center p-2 text-gray-900 rounded-lg hover:bg-gray-100 ">
                            {item}
                        </a>
                        </li>
                    )
                }
                </ul>
            }
        </div>
    </aside>
    <div className="p-4 sm:ml-64 mb-auto">
        <div className="grid grid-cols-1 gap-4 mb-4">
            {requiresApi && !globalState.apiHealthy ? <ApiUnavailableMessage/> : children}
        </div>
    </div>
    <SiteFooter/>
</div>
}