from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import fitz  # PyMuPDF
import io
import traceback
import os
from openai import OpenAI
import json
import base64
from pydantic import BaseModel

# -----------------------------------------------------------------
#  (PROMPT_LIBRARY, AI CLIENT, app, CORSMiddleware are all unchanged)
# -----------------------------------------------------------------
try:
    with open("prompts.json", "r") as f:
        PROMPT_LIBRARY = json.load(f)
    print("Prompt Library loaded successfully.")
except Exception as e:
    print(f"FATAL ERROR: Could not load prompts.json. {e}")
    PROMPT_LIBRARY = {}

client = OpenAI(
    api_key=os.environ.get("OPENAI_API_KEY"),
    base_url=os.environ.get("OPENROUTER_BASE_URL")
)

app = FastAPI()
origins = ["http://localhost:3000"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -----------------------------------------------------------------
#  (call_ai_model is unchanged)
# -----------------------------------------------------------------
def call_ai_model(model_name: str, system_prompt: str, text: str, images: list):
    message_content = []
    if text and text.strip():
        message_content.append({"type": "text", "text": text})
    for image_base64 in images:
        message_content.append(
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_base64}"}}
        )
    if not message_content:
        print(f"Skipping call to {model_name}, no content.")
        return "Public"
    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": message_content}
            ],
        )
        return response.choices[0].message.content.strip().replace('"', '').replace('*', '')
    except Exception as e:
        print(f"Error calling {model_name}: {e}")
        return "Error"

# -----------------------------------------------------------------
#  (call_json_model is unchanged)
# -----------------------------------------------------------------
def call_json_model(model_name: str, system_prompt: str, text: str):
    try:
        response = client.chat.completions.create(
            model=model_name,
            response_format={ "type": "json_object" },
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text}
            ]
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        print(f"Error calling {model_name} for JSON: {e}")
        return {"evidence": f"Error extracting evidence: {str(e)}", "reasoning": "Error in JSON model"}

# -----------------------------------------------------------------
#  (run_dual_validation is unchanged)
# -----------------------------------------------------------------
def run_dual_validation(prompt_key: str, text: str, images: list = []):
    prompt_config = PROMPT_LIBRARY.get(prompt_key)
    if not prompt_config:
        return {"classification": "Error", "reasoning": "Prompt key not found."}
    system_prompt = prompt_config["system_prompt"]
    
    model_a_name = "openai/gpt-4o"
    model_b_name = "google/gemini-2.0-flash-001" # Your working model
    
    result_a = call_ai_model(model_a_name, system_prompt, text, images)
    result_b = call_ai_model(model_b_name, system_prompt, text, images)

    final_classification = "No Consensus"
    consensus = False
    
    if result_a != "Error" and result_a == result_b:
        final_classification = result_a
        consensus = True
    else:
        final_classification = result_a
        
    return {
        "classification": final_classification,
        "consensus": consensus,
        "model_a_result": result_a,
        "model_b_result": result_b,
        "system_prompt": system_prompt
    }

# -----------------------------------------------------------------
#  (get_priority is unchanged)
# -----------------------------------------------------------------
def get_priority(classification: str):
    priority = {
        "Unsafe": 4,
        "Highly Sensitive": 3,
        "Confidential": 2,
        "Public": 1,
        "No Consensus": 0,
        "Not Sensitive": 0,
        "Safe": 0,
        "Error": 0
    }
    return priority.get(classification, 0)

# -----------------------------------------------------------------
#  MODIFIED: MAIN ENDPOINT (NEW 5-STEP TREE)
# -----------------------------------------------------------------
@app.post("/classify")
async def classify_document(file: UploadFile = File(...)):
    
    try:
        # --- 1. PRE-PROCESSING (Unchanged) ---
        file_content = await file.read()
        if file.content_type != "application/pdf":
            raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

        doc = fitz.open(stream=io.BytesIO(file_content), filetype="pdf")
        
        all_text = ""
        extracted_images = []
        total_pages = len(doc)
        
        for page_num in range(total_pages):
            page = doc.load_page(page_num)
            all_text += page.get_text() + "\n\n"
            
            for img in page.get_images(full=True):
                xref = img[0]
                base_image = doc.extract_image(xref)
                image_bytes = base_image["image"]
                image_base64 = base64.b64encode(image_bytes).decode("utf-8")
                extracted_images.append(image_base64)
        doc.close()

        text_for_ai = all_text
        images_for_ai = extracted_images
        tree_log = []
        
        # --- 2. DYNAMIC PROMPT TREE ---

        # --- TEXT ANALYSIS ---
        
        # STEP 1: Safety Check (Text)
        safety_text_result = run_dual_validation("safety_check_text", text_for_ai, [])
        tree_log.append({"step": "Safety Check (Text)", **safety_text_result})
        
        # STEP 2: PII Check (Text)
        pii_result = run_dual_validation("pii_check", text_for_ai, [])
        tree_log.append({"step": "PII Check (Text)", **pii_result})
        
        # STEP 3: Confidential Check (Text)
        conf_result = run_dual_validation("confidential_check", text_for_ai, [])
        tree_log.append({"step": "Confidential Check (Text)", **conf_result})

        # --- IMAGE ANALYSIS ---
        
        # STEP 4: Safety Check (Images)
        safety_image_result = {"classification": "Safe"} # Default
        if images_for_ai:
            safety_image_result = run_dual_validation("safety_check_image", "", images_for_ai)
            tree_log.append({"step": "Safety Check (Images)", **safety_image_result})
            
        # STEP 5: Vision Check (Sensitivity)
        vision_result = {"classification": "Public"} # Default
        if images_for_ai:
            vision_result = run_dual_validation("vision_check", "", images_for_ai)
            tree_log.append({"step": "Vision Check (Sensitivity)", **vision_result})

        
        # --- 3. FINAL CLASSIFICATION & REPORTING ---
        
        # Determine overall safety status
        safety_status = "Safe"
        if safety_text_result["classification"] == "Unsafe" or safety_image_result["classification"] == "Unsafe":
            safety_status = "Unsafe"
            
        # Determine highest SENSITIVITY classification
        final_classification = "Public" # Start at lowest
        
        if get_priority(pii_result["classification"]) > get_priority(final_classification):
            final_classification = pii_result["classification"]
            
        if get_priority(conf_result["classification"]) > get_priority(final_classification):
            final_classification = conf_result["classification"]
            
        if get_priority(vision_result["classification"]) > get_priority(final_classification):
            final_classification = vision_result["classification"]

        # [cite_start]Per TC5[cite: 1472], the final report should be "Confidential and Unsafe"
        # Our UI handles this with two badges. The "primary" classification is sensitivity,
        # unless the content is *only* unsafe and not sensitive, then we label it "Unsafe".
        if final_classification == "Public" and safety_status == "Unsafe":
            final_classification = "Unsafe"
            
        # Generate the report based on the *final sensitivity*
        final_report = {"reasoning": "Error", "evidence": "Error"}
        report_prompt_config = PROMPT_LIBRARY.get("generate_report_and_evidence")
        
        if report_prompt_config:
            report_system_prompt = report_prompt_config["system_prompt"].format(
                classification=final_classification
            )
            report_json = call_json_model(
                "openai/gpt-4o",
                report_system_prompt,
                text_for_ai
            )
            final_report["reasoning"] = report_json.get("reasoning", "Failed to generate reasoning.")
            final_report["evidence"] = report_json.get("evidence", "Failed to extract evidence snippet.")
        else:
            final_report["reasoning"] = "Failed to load report prompt."
            final_report["evidence"] = "Failed to load report prompt."

        # --- 4. RETURN FINAL RESPONSE ---
        return {
            "file_info": {
                "filename": file.filename,
                "total_pages": total_pages,
                "total_images": len(extracted_images),
            },
            "final_report": {
                "classification": final_classification,
                "safety_status": safety_status, # This is our separate safety flag
                "reasoning": final_report["reasoning"],
                "evidence": final_report["evidence"]
            },
            "tree_log": tree_log,
            "text_for_ai": text_for_ai,
            "images_for_ai": images_for_ai
        }
        
    except Exception as e:
        print(f"--- SERVER CRASHED ---")
        traceback.print_exc()
        print(f"------------------------")
        raise HTTPException(status_code=500, detail=f"Internal Server Error: {str(e)}. Check the terminal for more details.")

# -----------------------------------------------------------------
#  (RerunRequest class and /rerun_step endpoint are unchanged)
# -----------------------------------------------------------------
class RerunRequest(BaseModel):
    step_name: str
    new_system_prompt: str
    text_for_ai: str
    images_for_ai: list[str] = []
    model_a_name: str
    model_b_name: str

@app.post("/rerun_step")
async def rerun_step(request: RerunRequest):
    try:
        text_to_use = request.text_for_ai
        images_to_use = request.images_for_ai

        if "Vision Check" in request.step_name:
            text_to_use = ""
        elif "PII Check" in request.step_name or "Confidential Check" in request.step_name:
            images_to_use = []
        
        result_a = call_ai_model(
            request.model_a_name,
            request.new_system_prompt,
            text_to_use,
            images_to_use
        )
        result_b = call_ai_model(
            request.model_b_name,
            request.new_system_prompt,
            text_to_use,
            images_to_use
        )

        final_classification = "No Consensus"
        consensus = False
        if result_a != "Error" and result_a == result_b:
            final_classification = result_a
            consensus = True
        else:
            final_classification = result_a
        
        return {
            "classification": final_classification,
            "consensus": consensus,
            "model_a_result": result_a,
            "model_b_result": result_b,
            "system_prompt": request.new_system_prompt
        }
    except Exception as e:
        print(f"--- RERUN CRASHED ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Rerun failed: {str(e)}")