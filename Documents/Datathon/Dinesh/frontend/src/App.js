import React, { useState } from 'react';
import './App.css'; // We will also update this file

// --- (FeedbackForm component is unchanged) ---
function FeedbackForm({ result, onCorrection }) {
  const [feedback, setFeedback] = useState('');
  const [correctCategory, setCorrectCategory] = useState(result.final_report.classification);

  const handleSubmit = () => {
    console.log("--- HITL CORRECTION ---");
    console.log("User's Corrected Classification:", correctCategory);
    console.log("User's Feedback:", feedback);
    onCorrection(correctCategory, feedback); 
  };

  return (
    <div className="feedback-form">
      <h4>Provide Feedback</h4>
      <p>The AI's guess was **{result.final_report.classification}**. What should it have been?</p>
      <select 
        value={correctCategory} 
        onChange={(e) => setCorrectCategory(e.target.value)}
      >
        <option value="Public">Public</option>
        <option value="Confidential">Confidential</option>
        <option value="Highly Sensitive">Highly Sensitive</option>
        <option value="Unsafe">Unsafe</option>
      </select>
      <textarea
        placeholder="Explain why the AI was wrong..."
        value={feedback}
        onChange={(e) => setFeedback(e.target.value)}
      />
      <button onClick={handleSubmit} disabled={!feedback}>Submit Correction</button>
    </div>
  );
}

// --- (FinalReportCard component is unchanged) ---
function FinalReportCard({ report }) {
  const { classification, reasoning, evidence, safety_status } = report;
  return (
    <div className="report-card">
      <div className="report-header">
        <span className={`classification-badge ${classification.replace(' ', '-')}`}>
          {classification}
        </span>
        {safety_status && (
          <span className={`safety-badge ${safety_status.toLowerCase()}`}>
            {safety_status}
          </span>
        )}
      </div>
      <div className="report-section">
        <h3>AI Reasoning</h3>
        <p className="reasoning">"{reasoning}"</p>
      </div>
      <div className="report-section">
        <h3>Primary Evidence</h3>
        <div className="evidence-box">
        {typeof evidence === 'object' ? (
          <pre>{JSON.stringify(evidence, null, 2)}</pre>
        ) : (
          <blockquote>{evidence}</blockquote>
        )}
      </div>
      </div>
    </div>
  );
}

// --- NEW: PROMPT EDIT MODAL ---
function PromptEditModal({ step, textForAi, imagesForAi, onRerun, onClose }) {
  const [newPrompt, setNewPrompt] = useState(step.system_prompt || 'Could not load prompt.');
  const [isLoading, setIsLoading] = useState(false);

  const handleRerun = async () => {
    setIsLoading(true);
    
    // The data payload for our new /rerun_step endpoint
    const rerunRequest = {
      step_name: step.step,
      new_system_prompt: newPrompt,
      text_for_ai: textForAi,
      images_for_ai: imagesForAi,
      model_a_name: 'openai/gpt-4o', // We hardcode this for the demo
      model_b_name: "google/gemini-2.0-flash-001", // Make sure this matches your working model
    };

    try {
      const response = await fetch('http://localhost:8000/rerun_step', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(rerunRequest),
      });

      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || 'Failed to rerun step');
      }
      
      // Pass the new step data back to the App component
      onRerun(step.step, data);

    } catch (err) {
      alert(`Error: ${err.message}`);
    } finally {
      setIsLoading(false);
      onClose(); // Close the modal
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-content">
        <h3>Refine Prompt: {step.step}</h3>
        <p>Edit the prompt below and re-run this step.</p>
        <textarea
          className="prompt-editor"
          value={newPrompt}
          onChange={(e) => setNewPrompt(e.target.value)}
        />
        <div className="modal-actions">
          <button onClick={onClose} disabled={isLoading}>Cancel</button>
          <button onClick={handleRerun} disabled={isLoading} className="rerun-button">
            {isLoading ? 'Running...' : 'Re-run Step'}
          </button>
        </div>
      </div>
    </div>
  );
}


// --- MODIFIED: PromptTreeLog ---
// Now accepts an 'onEditStep' prop
function PromptTreeLog({ log, onEditStep }) {
  return (
    <div className="tree-log-card">
      <h3>Dynamic Prompt Tree Log</h3>
      <div className="log-container">
        {log.map((step, index) => (
          <div key={index} className="log-item">
            <div className="log-step-title">
              <span><strong>Step {index + 1}:</strong> {step.step}</span>
              
              {/* This is now a button */}
              <button 
                className={`consensus-badge ${step.consensus ? 'consensus-yes' : 'consensus-no'}`}
                onClick={() => onEditStep(step)}
              >
                {step.consensus ? 'Consensus' : 'No Consensus'}
              </button>
              
            </div>
            <div className="log-step-details">
              <span className="model-result">
                <strong>GPT:</strong> "{step.model_a_result}"
              </span>
              <span className="model-result">
                <strong>Gemini:</strong> "{step.model_b_result}"
              </span>
            </div>
            <div className="log-step-final">
              <strong>Step Result:</strong> {step.classification}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}


// --- MODIFIED: MAIN APP COMPONENT ---
function App() {
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [validationState, setValidationState] = useState('pending');
  
  // --- NEW STATE FOR PROMPT EDITING ---
  const [editingStep, setEditingStep] = useState(null); // Holds the step object
  const [textForAi, setTextForAi] = useState(''); // Store text
  const [imagesForAi, setImagesForAi] = useState([]); // Store images

  const handleFileChange = (event) => {
    setFile(event.target.files[0]);
    setResult(null);
    setError(null);
    setValidationState('pending');
    setEditingStep(null);
    setTextForAi('');
    setImagesForAi([]);
  };

  // This is the /classify call
  // This is the /classify call
  const handleSubmit = async (event) => {
    event.preventDefault(); // Prevent default form submission
    
    // Check if a file is selected
    if (!file) {
      setError("Please select a file first.");
      return;
    }

    // Set loading states
    setLoading(true);
    setError(null);
    setResult(null);
    setValidationState('pending');

    // --- THESE ARE THE MISSING LINES ---
    const formData = new FormData();
    formData.append('file', file);
    // --- END OF MISSING LINES ---

    try {
      const response = await fetch('http://localhost:8000/classify', {
        method: 'POST',
        body: formData, // Now 'formData' is defined
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || 'Network response was not ok');
      }
      
      // Store all the data from the backend
      setResult(data); 
      setTextForAi(data.text_for_ai); 
      setImagesForAi(data.images_for_ai);

    } catch (error) {
      setError(`Error: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };
  
  // --- (handleApprove, handleReject, handleCorrection are unchanged) ---
   const handleApprove = () => {
    setValidationState('approved');
    console.log("User approved classification:", result.final_report.classification);
  };
  
  const handleReject = () => {
    setValidationState('rejected');
  };
  
  const handleCorrection = (newClassification, feedback) => {
    setValidationState('approved');
    setResult(prevResult => ({
      ...prevResult,
      final_report: {
        ...prevResult.final_report,
        classification: newClassification,
        reasoning: `[Manually Corrected by User] ${feedback}`,
        evidence: `User corrected original AI classification of '${prevResult.final_report.classification}'`
      }
    }));
  };
  
  // --- NEW: Handler for updating the tree log after a re-run ---
  const handleRerunUpdate = (stepName, newStepData) => {
    setResult(prevResult => {
      // Find the step in the log and replace it
      const newTreeLog = prevResult.tree_log.map(step => {
        if (step.step === stepName) {
          return { ...step, ...newStepData }; // Merge new data into the step
        }
        return step;
      });
      
      return { ...prevResult, tree_log: newTreeLog };
    });
  };

  return (
    <div className="App">
      <header className="App-header">
        <h1>AI Document Classifier</h1>
        <p className="subtitle">With Dynamic Prompt Tree & HITL Feedback</p>
        
        <form onSubmit={handleSubmit} className="upload-form">
          {/* ... (form is unchanged) ... */}
          <input type="file" onChange={handleFileChange} accept="application/pdf" />
          <button type="submit" disabled={!file || loading}>
            {loading ? 'Analyzing...' : 'Analyze Document'}
          </button>
        </form>

        {loading && <div className="loading-spinner"></div>}
        {error && <div className="error-box"><strong>Error:</strong> {error}</div>}

        {/* --- MODIFIED: Results Container --- */}
        {result && (
          <div className="results-container">
            <FinalReportCard report={result.final_report} />
            <div className="hitl-section">
              {/* ... (HITL section is unchanged) ... */}
              {validationState === 'pending' && (
                <>
                  <h4>Human Validation Required</h4>
                  <p>The AI's final classification is <strong>{result.final_report.classification}</strong>. Please validate this result.</p>
                  <div className="hitl-buttons">
                    <button className="hitl-approve" onClick={handleApprove}>✓ Approve</button>
                    <button className="hitl-reject" onClick={handleReject}>✗ Reject</button>
                  </div>
                </>
              )}
              {validationState === 'approved' && (
                <div className="hitl-status-approved">
                  ✓ Approved by user.
                </div>
              )}
              {validationState === 'rejected' && (
                <FeedbackForm 
                  result={result} 
                  onCorrection={handleCorrection} 
                />
              )}
            </div>

            {/* MODIFIED: Pass the new prop */}
            <PromptTreeLog log={result.tree_log} onEditStep={setEditingStep} />
          </div>
        )}
        
        {/* --- NEW: Show the Modal --- */}
        {editingStep && (
          <PromptEditModal
            step={editingStep}
            // THIS IS THE CRITICAL MISSING PIECE.
            // We need to get this data from the backend.
            textForAi={result.text_for_ai} 
            imagesForAi={result.images_for_ai}
            onRerun={handleRerunUpdate}
            onClose={() => setEditingStep(null)}
          />
        )}

      </header>
    </div>
  );
}

export default App;