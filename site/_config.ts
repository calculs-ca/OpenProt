import lume from "lume/mod.ts";
import esbuild from "lume/plugins/esbuild.ts";
import sourceMaps from "lume/plugins/source_maps.ts";

import tailwindcss from "lume/plugins/tailwindcss.ts";
import postcss from "lume/plugins/postcss.ts";
import typography from "npm:@tailwindcss/typography@0.5.9";

const port = 3000

/**
 *  Thihs Lume application needs to serve the same html file ("single page"),
 *  regardless of the routes:
 *
 *  http://test.openprot.org/proteins  -->   http://test.openprot.org/
 *  http://test.openprot.org/downloads -->   http://test.openprot.org/
 *  etc...
 *
 *  This function does this, and in production, the FastAPI does the same.
 *
 *
 *     @static_file_router.get("/")
 *     @static_file_router.get("/proteins/{s:path}")
 *     @static_file_router.get("/downloads")
 *     @static_file_router.get("/downloads/{s:path}")
 *     @static_file_router.get("/documentation")
 *     def html_index(s=""):
 *         return FileResponse(os.path.join(
 *             static_root, "index.html"
 *         ))
 */
async function removePathFromURLIfNeeded(request, next) {

    const [prefix, path] = request.url.split(`:${port}`)

    if(path.match("/proteins.*") || path.match("/downloads.*")  || path.match("/documentation.*") || path.match("/contact.*") || path.match("/legal.*") || path.match("/publications.*") || path.match("/data-sources.*")) {
        const url = new URL(`${prefix}:${port}/`)
        return await next(new Request(url.href, {...request}))
    }
    else {
        return await next(request)
    }
}

const isProduction = Deno.env.get("PRODUCTION") === "True"

const apiHost = () => {

    const hostInEnv = Deno.env.get("openprot_api_host")
    if(hostInEnv) {
        return hostInEnv
    }

    if(!isProduction) {
        return "https://api-test.openprot.org"
    }

    const currentDir = Deno.cwd()

    if(currentDir.startsWith("/openprot-test/")) {
        return "https://api-test.openprot.org"
    }
    if(currentDir.startsWith("/openprot-review/")) {
        return "https://api-review.openprot.org"
    }
    return "https://api.openprot.org"
}


const site = lume({
    server: {
        middlewares: [removePathFromURLIfNeeded],
        port
    }
})

site
  .ignore("README.md")
  .ignore("app")
  .use(esbuild({
    extensions: [".jsx"],
    options: {
        jsxDev: ! isProduction,
        minify: isProduction
    }
  }))
  .use(sourceMaps({

  })).use(tailwindcss({
    extensions: [".html", ".jsx"],
    options: {
        plugins: [typography]
    }
  })).use(postcss())
  .copy("Acknowledgements.md")
  .copy("Documentation-v3.md")
  .copy("img")
;

site.data("static_path_prefix", isProduction ? "/static" : "")
site.data("openprot_api_host", apiHost())

export default site;
