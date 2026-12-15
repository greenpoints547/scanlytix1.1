import os, uuid, secrets, hashlib, hmac, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from functools import wraps
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import requests

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = Path(os.getenv('UPLOAD_DIR', BASE_DIR / 'uploads'))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {'jpg', 'jpeg', 'png'}
MAX_UPLOAD_BYTES = 12 * 1024 * 1024

app = Flask(__name__, static_folder=str(BASE_DIR / 'frontend' / 'dist'), static_url_path='')
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-only-change-this-secret')
app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_BYTES
db_url = os.getenv('DATABASE_URL', f"sqlite:///{BASE_DIR / 'scanlytix.db'}")
if db_url.startswith('postgres://'):
    db_url = db_url.replace('postgres://', 'postgresql+psycopg://', 1)
elif db_url.startswith('postgresql://'):
    db_url = db_url.replace('postgresql://', 'postgresql+psycopg://', 1)
app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True}
db = SQLAlchemy(app)
CORS(app, resources={r'/api/*': {'origins': os.getenv('CORS_ORIGINS', '*')}})

class Role(db.Model):
    __tablename__ = 'roles'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), unique=True, nullable=False)
    users = db.relationship('User', backref='role', lazy=True)

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    account_status = db.Column(db.String(20), default='active', nullable=False)

class Scan(db.Model):
    __tablename__ = 'scans'
    id = db.Column(db.Integer, primary_key=True)
    uploaded_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    patient_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    file_name = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(600), nullable=False)
    file_format = db.Column(db.String(20), nullable=False)
    scan_type = db.Column(db.String(30), default='CT Chest', nullable=False)
    upload_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    scan_status = db.Column(db.String(30), default='uploaded', nullable=False)
    uploader = db.relationship('User', foreign_keys=[uploaded_by_user_id])
    patient = db.relationship('User', foreign_keys=[patient_user_id])

class AnalysisRun(db.Model):
    __tablename__ = 'analysis_runs'
    id = db.Column(db.Integer, primary_key=True)
    scan_id = db.Column(db.Integer, db.ForeignKey('scans.id'), nullable=False)
    model_name = db.Column(db.String(100), default='DEMO-PIPELINE-NOT-A-MEDICAL-MODEL')
    model_version = db.Column(db.String(50), default='0.1-demo')
    analysis_status = db.Column(db.String(30), default='completed', nullable=False)
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    completed_at = db.Column(db.DateTime)
    scan = db.relationship('Scan', backref=db.backref('analyses', lazy=True))

class Prediction(db.Model):
    __tablename__ = 'predictions'
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey('analysis_runs.id'), nullable=False)
    disease_name = db.Column(db.String(100), nullable=False)
    confidence_score = db.Column(db.Numeric(5,2), nullable=False)
    severity_level = db.Column(db.String(30), nullable=False)
    prediction_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    analysis = db.relationship('AnalysisRun', backref=db.backref('predictions', lazy=True))

class Finding(db.Model):
    __tablename__ = 'findings'
    id = db.Column(db.Integer, primary_key=True)
    prediction_id = db.Column(db.Integer, db.ForeignKey('predictions.id'), nullable=False)
    finding_type = db.Column(db.String(100), nullable=False)
    location_description = db.Column(db.String(255))
    image_region = db.Column(db.String(255))
    heatmap_path = db.Column(db.String(500))
    finding_description = db.Column(db.Text)
    prediction = db.relationship('Prediction', backref=db.backref('findings', lazy=True))

class Report(db.Model):
    __tablename__ = 'reports'
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey('analysis_runs.id'), unique=True, nullable=False)
    reviewed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    report_title = db.Column(db.String(150), nullable=False)
    report_content = db.Column(db.Text, nullable=False)
    report_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    review_status = db.Column(db.String(30), default='pending', nullable=False)
    report_file_path = db.Column(db.String(500))
    analysis = db.relationship('AnalysisRun', backref=db.backref('report', uselist=False))
    reviewer = db.relationship('User', foreign_keys=[reviewed_by_user_id])


def serialize_scan(scan):
    latest = scan.analyses[-1] if scan.analyses else None
    return {'id': scan.id, 'file_name': scan.file_name, 'scan_type': scan.scan_type,
            'scan_status': scan.scan_status, 'upload_date': scan.upload_date.isoformat() + 'Z',
            'patient_name': scan.patient.full_name if scan.patient else 'Unassigned',
            'analysis_id': latest.id if latest else None}

def token_for(user):
    payload = {'sub': user.id, 'role': user.role.name, 'exp': int((datetime.now(timezone.utc) + timedelta(hours=12)).timestamp())}
    body = secrets.token_urlsafe(8) + '.' + json.dumps(payload, separators=(',', ':'))
    sig = hmac.new(app.config['SECRET_KEY'].encode(), body.encode(), hashlib.sha256).hexdigest()
    return body + '.' + sig

def current_user():
    header = request.headers.get('Authorization', '')
    if not header.startswith('Bearer '): return None
    try:
        body, sig = header[7:].rsplit('.', 1)
        expected = hmac.new(app.config['SECRET_KEY'].encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected): return None
        payload = json.loads(body.split('.', 1)[1])
        if payload['exp'] < int(datetime.now(timezone.utc).timestamp()): return None
        return db.session.get(User, int(payload['sub']))
    except Exception:
        return None

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user: return jsonify({'error': 'Please sign in again.'}), 401
        if user.account_status != 'active': return jsonify({'error': 'Account is inactive.'}), 403
        request.user = user
        return fn(*args, **kwargs)
    return wrapper

def staff_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user: return jsonify({'error': 'Please sign in again.'}), 401
        if user.role.name not in ('doctor', 'radiologist', 'admin'):
            return jsonify({'error': 'Doctor or radiologist access is required.'}), 403
        request.user = user
        return fn(*args, **kwargs)
    return wrapper

@app.errorhandler(413)
def too_large(_): return jsonify({'error': 'File is too large. Maximum size is 12 MB.'}), 413

@app.get('/api/health')
def health(): return jsonify({'status': 'ok', 'service': 'ScanLytix API'})

@app.post('/api/auth/register')
def register():
    data = request.get_json(silent=True) or {}
    name, email, password = (data.get('full_name') or '').strip(), (data.get('email') or '').strip().lower(), data.get('password') or ''
    role_name = (data.get('role') or 'patient').lower()
    if not name or len(name) < 2 or '@' not in email or len(password) < 8:
        return jsonify({'error': 'Enter your name, a valid email, and a password of at least 8 characters.'}), 400
    if role_name not in ('patient', 'doctor', 'radiologist'):
        return jsonify({'error': 'Invalid role.'}), 400
    if User.query.filter_by(email=email).first(): return jsonify({'error': 'An account with this email already exists.'}), 409
    role = Role.query.filter_by(name=role_name).first()
    user = User(role_id=role.id, full_name=name, email=email, password_hash=generate_password_hash(password))
    db.session.add(user); db.session.commit()
    return jsonify({'token': token_for(user), 'user': {'id': user.id, 'full_name': user.full_name, 'email': user.email, 'role': role.name}}), 201

@app.post('/api/auth/login')
def login():
    data = request.get_json(silent=True) or {}
    user = User.query.filter_by(email=(data.get('email') or '').strip().lower()).first()
    if not user or not check_password_hash(user.password_hash, data.get('password') or ''):
        return jsonify({'error': 'Email or password is incorrect.'}), 401
    if user.account_status != 'active': return jsonify({'error': 'Account is inactive.'}), 403
    return jsonify({'token': token_for(user), 'user': {'id': user.id, 'full_name': user.full_name, 'email': user.email, 'role': user.role.name}})

@app.get('/api/auth/me')
@login_required
def me():
    u = request.user
    return jsonify({'id': u.id, 'full_name': u.full_name, 'email': u.email, 'role': u.role.name})

@app.post('/api/scans')
@login_required
def upload_scan():
    f = request.files.get('file')
    if not f or not f.filename: return jsonify({'error': 'Choose a CT image to upload.'}), 400
    ext = secure_filename(f.filename).rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in ALLOWED_EXTENSIONS: return jsonify({'error': 'Only JPG, JPEG, and PNG images are supported in this prototype.'}), 400
    patient_id = request.form.get('patient_user_id', type=int)
    if patient_id and request.user.role.name not in ('doctor', 'radiologist', 'admin'):
        return jsonify({'error': 'Only clinical staff can assign a scan to another patient.'}), 403
    if patient_id and not db.session.get(User, patient_id): return jsonify({'error': 'Patient account not found.'}), 404
    safe_name = secure_filename(f.filename)[:150] or 'ct-image'
    stored_name = f'{uuid.uuid4().hex}_{safe_name}'
    storage_url = os.getenv('SUPABASE_URL')
    storage_key = os.getenv('SUPABASE_SERVICE_ROLE_KEY')
    bucket = os.getenv('SUPABASE_STORAGE_BUCKET', 'ct-scans')
    if storage_url and storage_key:
        object_path = f'{request.user.id}/{stored_name}'
        raw = f.read()
        response = requests.put(f"{storage_url.rstrip('/')}/storage/v1/object/{bucket}/{object_path}", data=raw, headers={'Authorization': f'Bearer {storage_key}', 'apikey': storage_key, 'Content-Type': f.mimetype or 'application/octet-stream', 'x-upsert': 'false'}, timeout=30)
        if response.status_code not in (200, 201): return jsonify({'error': 'Cloud image storage failed. Check Supabase Storage configuration.'}), 502
        saved_path = f'supabase://{bucket}/{object_path}'
    else:
        destination = UPLOAD_DIR / stored_name
        f.save(destination)
        saved_path = str(destination)
    scan = Scan(uploaded_by_user_id=request.user.id, patient_user_id=patient_id or (request.user.id if request.user.role.name == 'patient' else None),
                file_name=safe_name, file_path=saved_path, file_format=ext, scan_type='CT Chest', scan_status='uploaded')
    db.session.add(scan); db.session.commit()
    return jsonify(serialize_scan(scan)), 201

@app.get('/api/scans')
@login_required
def list_scans():
    q = Scan.query
    if request.user.role.name == 'patient': q = q.filter((Scan.patient_user_id == request.user.id) | (Scan.uploaded_by_user_id == request.user.id))
    scans = q.order_by(Scan.upload_date.desc()).limit(100).all()
    return jsonify([serialize_scan(s) for s in scans])

@app.get('/api/scans/<int:scan_id>/image')
@login_required
def scan_image(scan_id):
    scan = db.session.get(Scan, scan_id)
    if not scan: return jsonify({'error': 'Scan not found.'}), 404
    if request.user.role.name == 'patient' and scan.patient_user_id != request.user.id and scan.uploaded_by_user_id != request.user.id:
        return jsonify({'error': 'You do not have access to this scan.'}), 403
    if scan.file_path.startswith('supabase://'):
        storage_url = os.getenv('SUPABASE_URL'); storage_key = os.getenv('SUPABASE_SERVICE_ROLE_KEY')
        if not storage_url or not storage_key: return jsonify({'error': 'Cloud storage is not configured.'}), 503
        bucket_and_path = scan.file_path[len('supabase://'): ]
        response = requests.get(f"{storage_url.rstrip('/')}/storage/v1/object/{bucket_and_path}", headers={'Authorization': f'Bearer {storage_key}', 'apikey': storage_key}, timeout=30)
        if response.status_code != 200: return jsonify({'error': 'Could not retrieve scan image.'}), 502
        from flask import Response
        return Response(response.content, mimetype=f'image/{scan.file_format}')
    return send_from_directory(str(Path(scan.file_path).parent), Path(scan.file_path).name)

@app.post('/api/scans/<int:scan_id>/analyze')
@login_required
def analyze_scan(scan_id):
    scan = db.session.get(Scan, scan_id)
    if not scan: return jsonify({'error': 'Scan not found.'}), 404
    if request.user.role.name == 'patient' and scan.patient_user_id != request.user.id and scan.uploaded_by_user_id != request.user.id:
        return jsonify({'error': 'You do not have access to this scan.'}), 403
    # Deliberately simulated until a validated model is connected. Never describe these as a diagnosis.
    run = AnalysisRun(scan_id=scan.id, model_name='DEMO-PIPELINE-NOT-A-MEDICAL-MODEL', model_version='0.1-demo', analysis_status='completed', completed_at=datetime.utcnow())
    db.session.add(run); db.session.flush()
    p1 = Prediction(analysis_id=run.id, disease_name='Demo: pulmonary nodule review', confidence_score=0, severity_level='Not assessed')
    p2 = Prediction(analysis_id=run.id, disease_name='Demo: infection pattern review', confidence_score=0, severity_level='Not assessed')
    db.session.add_all([p1, p2]); db.session.flush()
    db.session.add(Finding(prediction_id=p1.id, finding_type='AI integration placeholder', location_description='Not analyzed', finding_description='Connect a trained and clinically validated model to produce actual image findings. No medical inference was performed.'))
    content = ('DEMONSTRATION REPORT — NOT A MEDICAL DIAGNOSIS\n\n'
               f'Scan: {scan.file_name}\n'
               'Modality: CT Chest\n'
               'Processing status: Upload and workflow test completed.\n\n'
               'AI analysis: No medical image model is connected. No disease prediction, confidence score, or severity assessment has been generated.\n\n'
               'Next step: A qualified radiologist must interpret the original scan. Do not use this demonstration report for clinical decisions.')
    report = Report(analysis_id=run.id, report_title=f'ScanLytix demonstration report #{run.id}', report_content=content, review_status='pending')
    db.session.add(report); scan.scan_status='analysis_demo_completed'; db.session.commit()
    return jsonify(analysis_payload(run)), 201

def analysis_payload(run):
    return {'analysis_id': run.id, 'scan_id': run.scan_id, 'status': run.analysis_status,
            'model_name': run.model_name, 'is_demo': True,
            'predictions': [{'id': p.id, 'disease_name': p.disease_name, 'confidence_score': float(p.confidence_score), 'severity_level': p.severity_level,
                             'findings': [{'finding_type': f.finding_type, 'location_description': f.location_description, 'description': f.finding_description} for f in p.findings]} for p in run.predictions],
            'report': {'id': run.report.id, 'title': run.report.report_title, 'content': run.report.report_content, 'review_status': run.report.review_status}}

@app.get('/api/analyses/<int:analysis_id>')
@login_required
def get_analysis(analysis_id):
    run = db.session.get(AnalysisRun, analysis_id)
    if not run: return jsonify({'error': 'Analysis not found.'}), 404
    if request.user.role.name == 'patient' and run.scan.patient_user_id != request.user.id and run.scan.uploaded_by_user_id != request.user.id:
        return jsonify({'error': 'You do not have access to this analysis.'}), 403
    return jsonify(analysis_payload(run))

@app.get('/api/reports')
@login_required
def reports():
    q = Report.query.join(AnalysisRun).join(Scan)
    if request.user.role.name == 'patient': q = q.filter((Scan.patient_user_id == request.user.id) | (Scan.uploaded_by_user_id == request.user.id))
    rows = q.order_by(Report.report_date.desc()).limit(100).all()
    return jsonify([{'id': r.id, 'analysis_id': r.analysis_id, 'title': r.report_title, 'date': r.report_date.isoformat() + 'Z', 'review_status': r.review_status, 'content': r.report_content, 'scan_name': r.analysis.scan.file_name} for r in rows])

@app.post('/api/reports/<int:report_id>/review')
@staff_required
def review_report(report_id):
    report = db.session.get(Report, report_id)
    if not report: return jsonify({'error': 'Report not found.'}), 404
    data = request.get_json(silent=True) or {}
    status = data.get('status')
    if status not in ('reviewed', 'needs_follow_up'):
        return jsonify({'error': 'Status must be reviewed or needs_follow_up.'}), 400
    report.review_status = status; report.reviewed_by_user_id = request.user.id
    db.session.commit()
    return jsonify({'id': report.id, 'review_status': report.review_status, 'reviewed_by': request.user.full_name})

@app.get('/api/dashboard')
@login_required
def dashboard():
    if request.user.role.name == 'patient':
        scans_q = Scan.query.filter((Scan.patient_user_id == request.user.id) | (Scan.uploaded_by_user_id == request.user.id))
    else: scans_q = Scan.query
    scans = scans_q.order_by(Scan.upload_date.desc()).limit(6).all()
    scan_ids = [s.id for s in scans_q.with_entities(Scan.id).all()]
    analysis_count = AnalysisRun.query.filter(AnalysisRun.scan_id.in_(scan_ids)).count() if scan_ids else 0
    report_q = Report.query.join(AnalysisRun).join(Scan)
    if request.user.role.name == 'patient': report_q = report_q.filter((Scan.patient_user_id == request.user.id) | (Scan.uploaded_by_user_id == request.user.id))
    return jsonify({'total_scans': len(scan_ids), 'analyses': analysis_count, 'reports': report_q.count(), 'recent_scans': [serialize_scan(s) for s in scans]})

@app.get('/api/reports/<int:report_id>/download')
@login_required
def download_report(report_id):
    report = db.session.get(Report, report_id)
    if not report: return jsonify({'error': 'Report not found.'}), 404
    if request.user.role.name == 'patient' and report.analysis.scan.patient_user_id != request.user.id and report.analysis.scan.uploaded_by_user_id != request.user.id:
        return jsonify({'error': 'You do not have access to this report.'}), 403
    from flask import Response
    return Response(report.report_content, mimetype='text/plain', headers={'Content-Disposition': f'attachment; filename=scanlytix-report-{report.id}.txt'})

@app.get('/')
def frontend_index():
    if app.static_folder and os.path.exists(os.path.join(app.static_folder, 'index.html')):
        return send_from_directory(app.static_folder, 'index.html')
    return jsonify({'service': 'ScanLytix API', 'message': 'Build the React frontend with npm run build.'})

@app.get('/<path:path>')
def frontend_assets(path):
    if app.static_folder and os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    if app.static_folder and os.path.exists(os.path.join(app.static_folder, 'index.html')):
        return send_from_directory(app.static_folder, 'index.html')
    return jsonify({'error': 'Not found.'}), 404

with app.app_context():
    db.create_all()
    for role_name in ('patient', 'doctor', 'radiologist', 'admin'):
        if not Role.query.filter_by(name=role_name).first(): db.session.add(Role(name=role_name))
    db.session.commit()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', 5000)), debug=os.getenv('FLASK_DEBUG') == '1')
