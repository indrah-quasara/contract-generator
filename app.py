import streamlit as st
import google.generativeai as genai
import docx
import json
import io
import fitz  # PyMuPDF to read PDFs
import os

# --- CONFIG ---
TEMPLATES_DIR = "templates"

# --- Page Configuration ---
st.set_page_config(
    page_title="Direct Document Assistant",
    page_icon="✨",
    layout="wide"
)

# --- State Management ---
initial_state = {
    "phase": "initial",
    "api_key_configured": False,
    "template_content": None,
    "questionnaire": None,
    "user_answers": None,
    "final_document": None
}
for key, value in initial_state.items():
    if key not in st.session_state:
        st.session_state[key] = value

# --- Main App UI ---
st.title("📄 Direct Document Assistant")
st.write("Select a `.docx` or `.pdf` template from the repository, and the AI will help you fill it out.")

# --- Sidebar for API Key Configuration ---
with st.sidebar:
    st.header("Configuration")
    st.markdown("Enter your Google AI API Key to start.")
    api_key = st.text_input("Gemini API Key", type="password")

    if st.button("Configure API Key"):
        if api_key:
            try:
                genai.configure(api_key=api_key)
                st.session_state.api_key_configured = True
                st.success("API Key configured successfully!")
            except Exception as e:
                st.error(f"Failed to configure API Key: {e}")
        else:
            st.warning("Please enter a valid API Key.")

if not st.session_state.api_key_configured:
    st.warning("Please configure your Gemini API Key in the sidebar to begin.")
    st.stop()

# ==============================================================================
# PHASE 1: INITIAL - Template Selection and Analysis
# ==============================================================================
if st.session_state.phase == "initial":
    st.header("Step 1: Choose and Analyze a Document")

    # List templates
    if not os.path.exists(TEMPLATES_DIR):
        st.error(f"Templates folder not found: {TEMPLATES_DIR}")
        st.stop()

    available_templates = [
        f for f in os.listdir(TEMPLATES_DIR)
        if f.lower().endswith(('.docx', '.pdf'))
    ]

    if not available_templates:
        st.error("No templates found in the templates folder.")
        st.stop()

    selected_template = st.selectbox(
        "Choose a template from the repository",
        available_templates
    )

    if selected_template:
        file_path = os.path.join(TEMPLATES_DIR, selected_template)
        raw_template_text = ""
        try:
            if selected_template.endswith('.docx'):
                document = docx.Document(file_path)
                full_text = []
                for para in document.paragraphs:
                    full_text.append(para.text)
                for table in document.tables:
                    for row in table.rows:
                        for cell in row.cells:
                            full_text.append(cell.text)
                raw_template_text = "\n".join(full_text)

            elif selected_template.endswith('.pdf'):
                with fitz.open(file_path) as doc:
                    full_text = [page.get_text() for page in doc]
                raw_template_text = "\n".join(full_text)

            # Clean and deduplicate
            lines = raw_template_text.split('\n')
            unique_lines = []
            for line in lines:
                stripped_line = line.strip()
                if stripped_line and (not unique_lines or unique_lines[-1] != stripped_line):
                    unique_lines.append(stripped_line)
            cleaned_template_text = "\n".join(unique_lines)

            st.session_state.template_content = cleaned_template_text
            st.text_area("Cleaned Template Preview", cleaned_template_text, height=200, disabled=True)

        except Exception as e:
            st.error(f"Error reading file: {e}")
            st.stop()

        if st.button("Analyze Document to Create Form", type="primary"):
            if not st.session_state.template_content.strip():
                st.error("Could not find any text in the selected document.")
            else:
                with st.spinner("AI is analyzing the document..."):
                    prompt_for_analysis = f"""
                    You are an expert AI assistant. Your task is to analyze the document text provided below and identify all placeholders, which are typically enclosed in square brackets like [VARIABLE].

                    Based on your analysis, you MUST create a JSON object. This JSON object must have a single key named "required_inputs", which is a list of objects. Each object in the list represents a placeholder you found and must contain three keys:
                    1. "field_name": A unique, machine-readable identifier in snake_case (e.g., "employee_name").
                    2. "question_german": A clear, user-friendly question in German asking for the information.
                    3. "type": The type of input, which must be one of "text", "date", or "number".

                    IMPORTANT: Your entire response must be ONLY the raw JSON object. Do not include any introductory text, explanations, or markdown formatting like ```json.

                    ---
                    DOCUMENT TEXT:
                    {st.session_state.template_content}
                    ---
                    """
                    try:
                        model = genai.GenerativeModel('gemini-1.5-pro')
                        response = model.generate_content(prompt_for_analysis)
                        st.session_state.questionnaire = json.loads(response.text)
                        st.session_state.phase = "form_displayed"
                        st.rerun()
                    except Exception as e:
                        st.error(f"An error occurred during AI analysis: {e}")
                        st.info("Debugging: Raw AI Response")
                        st.code(response.text if 'response' in locals() else "No response from AI.")

# ==============================================================================
# PHASE 2: FORM DISPLAYED - User Fills Out the Questionnaire
# ==============================================================================
elif st.session_state.phase == "form_displayed":
    st.header("Step 2: Fill in the Document Details")

    if not st.session_state.questionnaire or not st.session_state.questionnaire.get("required_inputs"):
        st.warning("The AI could not find any placeholders to fill in your document.")
        st.warning("Ensure your template contains variables in square brackets like `[Placeholder]`.")
        if st.button("Choose a different template"):
            st.session_state.phase = "initial"
            st.rerun()
    else:
        with st.form("user_input_form"):
            user_answers = {}
            for item in st.session_state.questionnaire.get("required_inputs", []):
                field_name = item.get("field_name", "unknown_field")
                question = item.get("question_german", "Unknown question")
                field_type = item.get("type", "text")

                if field_type == "number":
                    user_answers[field_name] = st.number_input(question, step=1)
                elif field_type == "date":
                    user_answers[field_name] = st.text_input(question, help="Recommended format: YYYY-MM-DD")
                else:
                    user_answers[field_name] = st.text_input(question)

            submitted = st.form_submit_button("Generate Final Document", type="primary")
            if submitted:
                st.session_state.user_answers = user_answers
                st.session_state.phase = "generating"
                st.rerun()

# ==============================================================================
# PHASE 3: GENERATING & COMPLETE - Create and Display Final Document
# ==============================================================================
elif st.session_state.phase in ["generating", "complete"]:
    if st.session_state.phase == "generating":
        with st.spinner("AI is drafting the final document..."):
            prompt_for_generation = f"""
            You are an expert AI assistant. Your task is to generate a final, clean document.
            You will be given the original document template and a JSON object containing the user's answers.
            Replace every placeholder in the original template with the corresponding value from the user's answers.

            IMPORTANT: Your entire response must be ONLY the final, clean document text. Do not add commentary, titles, explanations, or markdown formatting. Ensure the contract is in German.

            ---
            ORIGINAL TEMPLATE:
            {st.session_state.template_content}
            ---
            USER'S ANSWERS (JSON):
            {json.dumps(st.session_state.user_answers, indent=2, ensure_ascii=False)}
            ---
            """
            try:
                model = genai.GenerativeModel('gemini-1.5-pro')
                response = model.generate_content(prompt_for_generation)
                st.session_state.final_document = response.text
                st.session_state.phase = "complete"
                st.rerun()
            except Exception as e:
                st.error(f"An error occurred during document generation: {e}")
                st.session_state.phase = "form_displayed"
                st.rerun()

    if st.session_state.phase == "complete":
        st.header("Step 3: Your Document Is Ready!")
        st.success("The document has been successfully generated below.")
        st.text_area("Final Document", st.session_state.final_document, height=500)

        doc_to_download = docx.Document()
        doc_to_download.add_paragraph(st.session_state.final_document)
        bio = io.BytesIO()
        doc_to_download.save(bio)
        bio.seek(0)

        st.download_button(
            label="Download as .docx",
            data=bio,
            file_name="Generated_Document.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )

        if st.button("Start Over"):
            for key in initial_state:
                if key != "api_key_configured":
                    st.session_state[key] = initial_state[key]
            st.rerun()
