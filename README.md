## Project Title: *Mining Business Processes from Event Logs*  

### **Student Name:** *Sahab Taali*  
### **Student Email:** *st598@student.le.ac.uk*  
### **Supervisor:** *Dr. Artur Boronat (ab373)*  
### **MSc Programme:** *Cloud Computing*  

---

## **1. Project Description**  

Process mining extracts knowledge from event logs to optimize workflows. Traditional process discovery techniques, such as the **Alpha-algorithm**, assume structured logs, making them **sensitive to noise, missing events, and inconsistencies** (van der Aalst, 2016). This project aims to **enhance process discovery by integrating LLM-assisted preprocessing** into the **Alpha-algorithm pipeline**, improving accuracy in real-world scenarios.  

The **proposed approach** will develop an **AI-based preprocessing module** to classify event traces, reconstruct missing steps, and clean noisy logs. It will compare **Alpha-algorithm, Alpha+LLM preprocessing, and Inductive Miner**, evaluating their performance on fitness, precision, generalization, and computational efficiency. Discovered models will be **deployed to Camunda BPMS via REST API** for validation.  

---

## **2. Dataset & Preprocessing**  

- **Dataset:** Standard **XES-based event logs** (e.g., BPI Challenge datasets).  
- **Preprocessing Steps:**  
  - **Cleaning & Filtering:** Handling missing values, removing duplicate traces.  
  - **Event Ordering:** Ensuring correct sequence for process discovery.  
  - **LLM-Assisted Classification:** Identifying and reconstructing missing events.  

---

## **3. Implementation Approach**  

- **Process Mining Framework:** **Python with PM4Py**.  
- **LLM-Assisted Preprocessing:** AI-based enhancement of event log structuring.  
- **Process Discovery:**  
  - **Baseline:** Alpha-algorithm.  
  - **Enhanced:** Alpha with LLM preprocessing.  
  - **Benchmark:** Inductive Miner.  
- **BPMS Integration:** Discovered models will be deployed to **Camunda BPMS via REST API**.  

---

## **4. Evaluation Strategy**  

Performance will be assessed using:  
- **Fitness** – How well the discovered model aligns with the input event log (van der Aalst, 2016).  
- **Precision** – Whether the discovered model avoids extra behavior not in the log.  
- **Generalization** – The model’s ability to handle unseen cases.  
- **Performance** – Computational efficiency, including execution time and resource utilization.  

---

## **5. Process Visualization & Model Analysis**  

- **Graphviz** – Primary tool for process model visualization.  
- **BPMN.io** – Alternative visualization for workflow diagrams.  
- **PM4Py’s built-in tools** – Used for model conformance checking and performance analysis.  

---

## **6. Requirements**  

### **Essential:**  
- Implement **Alpha-algorithm using PM4Py**.  
- Develop a **preprocessing module** to improve event log quality.  
- Integrate **LLM-assisted classification** for event structuring.  
- Compare **Alpha, Alpha+LLM, and Inductive Miner**.  
- Deploy discovered models to **Camunda BPMS via REST API**.  

### **Desirable:**  
- Analyze performance across **structured and unstructured logs**.  
- Optimize **Alpha’s dependency threshold tuning**.  
- Extend visualization with **Graphviz and BPMN.io**.  

### **Optional (Time-Permitting):**  
- Experiment with **LLM-based process model discovery**.  
- Optimize preprocessing for **scalability in cloud environments**.  
- Develop an **interactive dashboard** for process analysis.  

---

## **7. Project Timeline**  

| **Task**                                    | **Start Date** | **End Date** | **Duration** |
|---------------------------------------------|--------------|--------------|--------------|
| Project Planning & Literature Review       | 17-Feb-2024  | 25-Feb-2024  | 1 week       |
| Dataset Selection & Preprocessing          | 26-Feb-2024  | 10-Mar-2024  | 2 weeks      |
| Alpha-Algorithm & Inductive Miner Implementation | 11-Mar-2024  | 24-Mar-2024  | 2 weeks      |
| LLM-Assisted Preprocessing Integration     | 25-Mar-2024  | 07-Apr-2024  | 2 weeks      |
| Evaluation & Performance Comparison        | 08-Apr-2024  | 21-Apr-2024  | 2 weeks      |
| Process Model Deployment to Camunda BPMS   | 22-Apr-2024  | 28-Apr-2024  | 1 week       |
| Final Testing & Refinements                | 29-Apr-2024  | 05-May-2024  | 1 week       |
| Final Report Writing & Submission          | 06-May-2024  | 15-May-2024  | 1.5 weeks    |
| Project Presentation & Viva Preparation    | 16-May-2024  | 23-May-2024  | 1 week       |

---

## **8. Risk Plan**  

| **Risk**                                  | **Impact**  | **Likelihood** | **Mitigation Strategy** |
|------------------------------------------|------------|----------------|--------------------------|
| **Dataset Issues** (missing or inconsistent data) | High | Medium | Implement preprocessing and manual verification. |
| **LLM Integration Challenges** (model performance issues) | High | Medium | Experiment with different models, optimize processing. |
| **Algorithm Performance Limitations** | Medium | Medium | Tune Alpha parameters, compare alternative methods. |
| **Camunda Integration Issues** | Medium | Low | Use API documentation, test integration in phases. |
| **Time Constraints** (unexpected delays) | High | Medium | Follow timeline strictly, allocate buffer weeks. |
| **Software Bugs or Errors** | Low | High | Regular unit testing, maintain version control. |
| **Documentation & Report Writing Delays** | Low | Medium | Set weekly milestones for writing. |
| **Hardware or System Failures** | Low | Low | Use cloud-based backups, ensure stable development environment. |

---

## **9. Information About This Repository**  

This repository is used **individually** for developing this project. **Regular commits and version control** are followed to maintain progress.  
