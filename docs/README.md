ResumeCareerAI 🚀

AI-Based Resume Screening System and Career Intelligence System Using NLP and Machine Learning

ResumeCareerAI is an intelligent resume screening and career intelligence platform designed to simplify the recruitment process and help job seekers identify skill gaps and improve their career opportunities.

The system uses Natural Language Processing (NLP), Machine Learning and text similarity techniques to analyze resumes, match candidates with job requirements and support recruiters in candidate screening.

🌟 Key Features

👨‍💻 Job Seeker Portal

- User registration and secure login.
- Upload resumes in PDF and DOCX formats.
- Automatic resume parsing and information extraction.
- ATS score and resume quality score.
- Resume history and results dashboard.
- Browse available job opportunities.
- Compare resumes with job descriptions.
- Identify matched and missing skills.
- Apply for jobs and track application status.
- Personalized learning roadmap based on missing skills.
- Profile management.

🏢 Recruiter Portal

- Separate recruiter authentication.
- Recruiter dashboard with application statistics.
- Create, edit and manage job postings.
- View applicants for recruiter-owned jobs.
- Resume inspection and candidate details.
- NLP-based resume matching and candidate ranking.
- TF-IDF and Cosine Similarity-based matching.
- SVM-based resume classification.
- Update application status:
  - Applied
  - Under Review
  - Shortlisted
  - Rejected
- Recruiter profile management.

🧠 AI and Machine Learning Techniques

Technique| Purpose
NLP| Resume text processing and analysis
TF-IDF| Convert text into numerical features
Cosine Similarity| Measure resume and job description similarity
SVM (LinearSVC)| Classify resumes into job categories
Skill Extraction| Identify matched and missing skills

The system uses separate approaches for resume-job similarity and resume classification.

🛠️ Technologies Used

Frontend

- HTML5
- CSS3
- JavaScript
- Bootstrap

Backend

- Python
- Flask

Database

- MySQL / MariaDB

AI and Machine Learning

- Scikit-learn
- Natural Language Processing
- TF-IDF
- Cosine Similarity
- Support Vector Machine (SVM)

Libraries

- PyMuPDF
- python-docx
- MySQL Connector
- Werkzeug

Tools

- Visual Studio Code
- XAMPP
- Git
- GitHub

⚙️ Installation and Setup

1. Clone the repository

git clone https://github.com/bhoomika8453-spec/ResumeCareerAI.git

2. Open the project

cd ResumeCareerAI

3. Create a virtual environment

python -m venv venv

4. Activate the environment

Windows PowerShell:

.\venv\Scripts\Activate.ps1

5. Install dependencies

pip install -r requirements.txt

6. Configure MySQL

- Install and start XAMPP.
- Start Apache and MySQL/MariaDB.
- Create a database named "resume_career_ai".
- Import the project's database schema if provided.
- Configure your database connection settings.

7. Configure environment variables

Set your Flask secret key and database credentials using environment variables. Never publish real credentials in the repository.

8. Run the application

python app.py

Open your browser and visit:

http://127.0.0.1:5000/

📁 Project Structure

ResumeCareerAI/
│
├── app.py
├── requirements.txt
├── train_svm.py
├── .gitignore
├── README.md
│
├── backend/
│   ├── models/
│   ├── routes/
│   ├── services/
│   └── utils/
│
├── frontend/
│   ├── templates/
│   └── static/
│
├── ml_models/
│
└── database/

🎯 Project Objectives

- Automate important parts of resume screening.
- Reduce manual effort in recruitment.
- Improve candidate-job matching.
- Help recruiters identify suitable candidates.
- Help job seekers understand their skill gaps.
- Provide learning recommendations for career development.

🔮 Future Enhancements

- Advanced resume analysis using improved NLP models.
- Expanded resume classification datasets.
- Enhanced job recommendation algorithms.
- AI-powered interview preparation.
- AI-assisted resume building.
- Additional career intelligence features.

🤝 Contribution

Contributions, suggestions and improvements are welcome!

1. Fork this repository.
2. Create a new branch.
3. Make your changes.
4. Submit a pull request.

👩‍💻 Project

Project Name: ResumeCareerAI

Domain: Artificial Intelligence and Machine Learning

Category: Resume Screening and Career Intelligence

---

⭐ If you find this project useful, consider giving this repository a star!