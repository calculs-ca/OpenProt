import { HeaderWithModal } from "../utils.jsx";

// Post-Translational Modifications viewer.
// TODO: replace the placeholder below with a D3 visualization of PTM sites
// along the protein sequence (e.g. lollipop plot keyed by Unimod accession).
const PtmViewer = ({species_sn, protein_seq_id, protein_sequence}) => {
    return (
        <div className="shadow-[0px_0px_6px_0px_rgba(0,0,0,0.2)] rounded p-3 mt-3 mr-3">
            <div className="border-b width-full border-slate-200">
                <HeaderWithModal title="Post-Translational Modifications">
                    <p>Visualization of post-translational modifications (PTMs) detected on this protein.</p>
                    <p>The chart will show PTM sites along the protein sequence, grouped by modification type (Unimod accession).</p>
                </HeaderWithModal>
            </div>
            <div className="mt-4 flex h-64 items-center justify-center rounded border border-dashed border-slate-300 bg-slate-50 text-slate-500">
                <div className="text-center">
                    <div className="text-sm font-medium">PTM visualization coming soon</div>
                    <div className="text-xs mt-1">D3 chart placeholder</div>
                </div>
            </div>
        </div>
    );
};

export default PtmViewer;
