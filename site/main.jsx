import React, {useState, useEffect} from "react"
import ReactDOM from "react-dom/client"
import {
    createBrowserRouter,
    createRoutesFromElements,
    RouterProvider,
    Route
} from "react-router-dom";

import Home from "./app/screens/Home.jsx"
import Search from "./app/screens/Search.jsx"
import {fetchDomains, apiFailureEvent} from "./app/rest.js";
import ProteinSummary from "./app/screens/ProteinSummary.jsx";
import Downloads from "./app/screens/Downloads.jsx";
import Documentation from "./app/screens/Documentation.jsx";
import Contact from "./app/screens/Contact.jsx";
import Legal from "./app/screens/Legal.jsx";
import Publications from "./app/screens/Publications.jsx";
import MsStatusReport from "./app/screens/MsStatusReport.jsx";

export const OpenProtGlobalContext = React.createContext(null)

const Root = () => {

    const [globalState, setGlobalState] = useState({apiHealthy: true})

    const markApiHealth = healthy => setGlobalState(s => ({...s, apiHealthy: healthy}))

    const checkApiHealth = () => {
        fetch(`${window.openprot_api_host}/api/2.0/HS/downloads`, {signal: AbortSignal.timeout(5000)})
            .then(res => markApiHealth(res.ok))
            .catch(() => markApiHealth(false))
    }

    useEffect(() => {
        checkApiHealth()
    }, [])

    useEffect(() => {
        const markApiUnhealthy = () => markApiHealth(false)
        window.addEventListener(apiFailureEvent, markApiUnhealthy)
        return () => window.removeEventListener(apiFailureEvent, markApiUnhealthy)
    }, [])

    useEffect(() => {
        if (globalState.apiHealthy) {
            return
        }
        const poll = setInterval(checkApiHealth, 2 * 60 * 1000)
        return () => clearInterval(poll)
    }, [globalState.apiHealthy])

    return <OpenProtGlobalContext.Provider value={{globalState, setGlobalState}}>
        <RouterProvider router={router} />
    </OpenProtGlobalContext.Provider>
}

/**
 *
 *  To add new routes, see the doc for removePathFromURLIfNeeded function in  Lume config : ./_config.ts
 */

const routes = ()=> <>
    <Route
        path="/"
        element={<Home/>}
    />
    <Route
        path="/proteins"
        loader={async ({params}) => new Response("", {
          status: 302,
          headers: {
            Location: '/proteins/HS',
          },
        })}
    />
    <Route
        path="/proteins/:species_sn"
        loader={
            async ({params}) => {
                return params.species_sn
            }
        }
        element={<Search />}
    />
    <Route
        path="/downloads"
        element={<Downloads species_sn={"HS"}/>}
    />
    <Route
        path="/documentation"
        element={<Documentation />}
    />
    <Route
        path="/contact"
        element={<Contact />}
    />
    <Route
        path="/legal"
        element={<Legal />}
    />
    <Route
        path="/publications"
        element={<Publications />}
    />
    <Route
        path="/data-sources"
        element={<MsStatusReport />}
    />
    <Route
        path="/proteins/:species_sn/:protein_seq_id"
        loader={
            async ({params}) => {
                return {species_sn: params.species_sn, protein_seq_id: params.protein_seq_id}
            }
        }
        element={<ProteinSummary />}
    />
</>



// created once: a new router on each Root render would remount every screen, and their API calls with them
const router = createBrowserRouter(createRoutesFromElements(routes()))

ReactDOM.createRoot(document.getElementById("app")).render(
  <React.StrictMode>
      <Root/>
  </React.StrictMode>
);