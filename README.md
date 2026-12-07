# Attendance Management System: 3-Tier Architecture on AWS

![AWS](https://img.shields.io/badge/AWS-EC2%20%7C%20RDS%20%7C%20VPC-FF9900?logo=amazonaws&logoColor=white)
![Python](https://img.shields.io/badge/Python-Flask-3776AB?logo=python&logoColor=white)
![MySQL](https://img.shields.io/badge/Database-MySQL-4479A1?logo=mysql&logoColor=white)
![Nginx](https://img.shields.io/badge/Web%20server-Nginx-009639?logo=nginx&logoColor=white)

A simple attendance system (add students, mark daily attendance, view attendance percentages) deployed as a **3-tier application on AWS**. The focus of the project is the cloud architecture: a custom VPC with public and private subnets, chained security groups, and a database that is never exposed to the internet.

![Architecture diagram](docs/aws-architecture-final.png)

---

## Table of contents

- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Security design](#security-design)
- [Project structure](#project-structure)
- [API reference](#api-reference)
- [Run locally](#run-locally)
- [Deploy on AWS (step by step)](#deploy-on-aws-step-by-step)
- [Second Availability Zone](#second-availability-zone)
- [Screenshots](#screenshots)
- [Cost and cleanup](#cost-and-cleanup)
- [Troubleshooting](#troubleshooting)
- [Future improvements](#future-improvements)
- [What I learned](#what-i-learned)

---

## Features

- **Students:** add and delete students by roll number and name
- **Mark attendance:** choose a date, mark each student Present or Absent, and save (saving again for the same date updates the records, with no duplicates)
- **Report:** days present, total days, and attendance percentage per student, with anyone under 75% highlighted
- **Health check endpoint** for quick service verification

## Architecture

| Tier | AWS service | Subnet | Role |
|---|---|---|---|
| Presentation | EC2 + Nginx | Public | Serves the HTML/JS frontend and reverse-proxies `/api/` to the app tier |
| Application | EC2 + Gunicorn + Flask | Private | REST API and business logic |
| Data | RDS MySQL | Private | Persistent storage, **Public access: No** |

**Request flow**

```
Browser -> Internet Gateway -> Web server (Nginx, public subnet)
                                   | /api/ requests only (TCP 5000)
                                   v
                              App server (Flask, private subnet)
                                   | TCP 3306
                                   v
                              RDS MySQL (private subnet)
```

**Network layout**

| Component | Value |
|---|---|
| VPC CIDR | `10.0.0.0/16` |
| Subnets | Public and private subnets across 2 Availability Zones |
| Internet access | Internet Gateway on the public route table only |
| NAT Gateway | None (deliberately, to avoid hourly cost) |
| Private route tables | `local` route only, so no path to or from the internet |

## Tech stack

- **Cloud:** AWS VPC, EC2, RDS, Security Groups, AMI, Internet Gateway
- **Web server:** Nginx (static hosting and reverse proxy)
- **Backend:** Python 3, Flask, Gunicorn, PyMySQL
- **Database:** MySQL 8 (RDS)
- **Frontend:** HTML, CSS, vanilla JavaScript
- **Process management:** systemd
- **OS:** Amazon Linux 2023

## Security design

- **Only the web tier is public.** The app server has no public IP, and the database has Public access set to No.
- **Chained security groups** (least privilege): each tier accepts traffic only from the tier in front of it.

| Security group | Inbound rule | Source |
|---|---|---|
| `web-sg` | HTTP 80 | `0.0.0.0/0` |
| `web-sg` | SSH 22 | My IP only |
| `app-sg` | TCP 5000 | `web-sg` |
| `app-sg` | SSH 22 | `web-sg` (jump through the web server) |
| `db-sg` | MySQL 3306 | `app-sg` |

- **No secrets in code.** Database credentials are read from environment variables (`app.env`, excluded from Git).
- **Parameterised SQL queries** protect against SQL injection, and the frontend escapes all rendered values.
- **Budget alert** configured to catch unexpected charges early.

## Project structure

```
attendance-system/
├── backend/
│   ├── app.py                 # Flask REST API
│   ├── requirements.txt
│   ├── schema.sql             # Database tables
│   ├── attendance.service     # systemd unit for Gunicorn
│   └── app.env.example        # Environment variable template
├── frontend/
│   └── index.html             # Single-page UI
├── nginx/
│   └── api.conf               # Reverse proxy rule
├── docs/
│   ├── aws-architecture-final.png
│   ├── aws-architecture-final.svg
│   └── screenshots/               # deployment proof (AWS console and app)
├── .gitignore
└── README.md
```

## API reference

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Service health check |
| GET | `/api/students` | List all students |
| POST | `/api/students` | Add a student (`roll_no`, `name`) |
| DELETE | `/api/students/<id>` | Delete a student and their records |
| GET | `/api/attendance?date=YYYY-MM-DD` | Attendance for a date |
| POST | `/api/attendance` | Save attendance (`date`, `records[]`) |
| GET | `/api/report` | Present days, total days and percentage per student |

## Run locally

Tested on Ubuntu/Debian. You need Python 3 and MariaDB (a drop-in MySQL replacement).

```bash
# 1. Install dependencies
sudo apt update
sudo apt install -y python3 python3-venv python3-pip mariadb-server
sudo systemctl enable --now mariadb

# 2. Create the database and a user
sudo mariadb < backend/schema.sql
sudo mariadb -e "CREATE USER 'attuser'@'localhost' IDENTIFIED BY 'attpass'; \
                 GRANT ALL ON attendance.* TO 'attuser'@'localhost'; FLUSH PRIVILEGES;"

# 3. Set up Python
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

Locally there is no Nginx, so let Flask serve the page. Add this to `backend/app.py` (after `app = Flask(__name__)`), and add `send_from_directory` to the Flask import:

```python
@app.get("/")
def home():
    return send_from_directory(os.path.join(app.root_path, "..", "frontend"), "index.html")
```

Then run:

```bash
export DB_HOST=127.0.0.1 DB_USER=attuser DB_PASSWORD=attpass DB_NAME=attendance
python app.py
```

Open <http://localhost:5000>.

## Deploy on AWS (step by step)

Use one region for everything (this project used `ap-southeast-2`). Keep the console's region selector on it throughout.

### Step 0: Account safety

1. Enable MFA on the root account.
2. In **Billing -> Budgets**, create a small monthly budget (for example $5) with an email alert.

### Step 1: Create the VPC

**VPC -> Create VPC -> "VPC and more"**

| Setting | Value |
|---|---|
| Name | `attendance` |
| IPv4 CIDR | `10.0.0.0/16` |
| Availability Zones | 2 |
| Public subnets | 2 |
| Private subnets | 2 |
| **NAT gateways** | **None** |
| VPC endpoints | None |

The second private subnet is required because an RDS DB subnet group must span at least two AZs.

### Step 2: Create the security groups

In **EC2 -> Security Groups**, create them in this order (each one refers to the previous). Use the rules from the [Security design](#security-design) table. For source fields that say a group name, type `sg-` and select the group instead of entering an IP. Leave outbound rules at the default (allow all).

### Step 3: Create the RDS database

1. **RDS -> Subnet groups -> Create:** name `attendance-db-subnets`, VPC `attendance`, select only the **private** subnets.
2. **RDS -> Create database:**
   - Standard create, **MySQL**, Free tier template (or Sandbox/Dev-Test with the smallest class)
   - Single-AZ, instance class `db.t3.micro` or `db.t4g.micro`
   - Identifier `attendance-db`, master username `admin`, self-managed password (save it)
   - Storage: 20 GiB gp3, **storage autoscaling off**
   - Connectivity: VPC `attendance`, subnet group `attendance-db-subnets`, **Public access: No**, security group `db-sg`
   - Performance Insights and Enhanced Monitoring off, backup retention 1 day
3. When the status is **Available**, copy the **endpoint**.

### Step 4: Build the app tier

A private subnet has no internet access, so the app server is built in a public subnet first and then cloned into a private one using an AMI. This avoids the cost of a NAT Gateway.

**4.1 Launch a temporary build server**

| Field | Value |
|---|---|
| Name | `app-build` |
| AMI | Amazon Linux 2023 |
| Type | `t3.micro` (free-tier eligible) |
| Key pair | Create `attendance-key` (`.pem`) |
| Subnet | A **public** subnet, auto-assign public IP **enabled** |
| Security group | `app-sg` (temporarily add SSH from My IP) |

**4.2 Copy the backend and connect** (from your PC)

```bash
chmod 400 ~/Downloads/attendance-key.pem
scp -i ~/Downloads/attendance-key.pem -r backend ec2-user@<APP_BUILD_PUBLIC_IP>:~/
ssh -i ~/Downloads/attendance-key.pem ec2-user@<APP_BUILD_PUBLIC_IP>
```

**4.3 Install and configure** (on the server)

```bash
sudo dnf install -y python3-pip mariadb105
cd ~/backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

cp app.env.example app.env
nano app.env                      # RDS endpoint, admin, password

mysql -h <RDS_ENDPOINT> -u admin -p < schema.sql

sudo cp attendance.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now attendance
```

**4.4 Test before freezing the image**

```bash
curl localhost:5000/api/health      # {"status":"ok"}
curl localhost:5000/api/students    # []   (this one proves the database connection)
```

If it fails: `sudo journalctl -u attendance -n 50 --no-pager`.

**4.5 Create the AMI and launch the private app server**

1. **EC2 -> Instances -> `app-build` -> Actions -> Image and templates -> Create image**, named `attendance-app-ami`. Wait until it is **Available**.
2. Launch an instance from that AMI: name `app-server`, same key pair, a **private** subnet, **auto-assign public IP disabled**, security group `app-sg`.
3. Note its **Private IPv4 address**.
4. Terminate `app-build` and delete the temporary SSH-from-My-IP rule on `app-sg`.

> The AMI contains `app.env` with the database password. Keep the AMI private and never share it.

### Step 5: Build the web tier

Edit `nginx/api.conf` and replace `APP_PRIVATE_IP` with the app server's private IP:

```nginx
location /api/ {
    proxy_pass http://<APP_PRIVATE_IP>:5000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
}
```

Launch `web-server`: Amazon Linux 2023, `attendance-key`, a **public** subnet, auto-assign public IP **enabled**, security group `web-sg`. Then:

```bash
scp -i ~/Downloads/attendance-key.pem frontend/index.html nginx/api.conf ec2-user@<WEB_PUBLIC_IP>:~/
ssh -i ~/Downloads/attendance-key.pem ec2-user@<WEB_PUBLIC_IP>
```

```bash
sudo dnf install -y nginx
sudo cp ~/index.html /usr/share/nginx/html/index.html
sudo cp ~/api.conf /etc/nginx/default.d/api.conf
sudo nginx -t
sudo systemctl enable --now nginx
```

### Step 6: Test

Open `http://<WEB_PUBLIC_IP>` (use `http`, not `https`). Add a student, mark attendance, and check the Report tab. That request travels through all three tiers.

To inspect the private app server, jump through the web server:

```bash
ssh-add ~/Downloads/attendance-key.pem
ssh -A -J ec2-user@<WEB_PUBLIC_IP> ec2-user@<APP_PRIVATE_IP>
curl localhost:5000/api/students
```

## Second Availability Zone

The web and app tiers also run in a second AZ. To add it:

1. Launch a second app server from `attendance-app-ami` in the **private subnet of the other AZ** (`app-sg`, no public IP).
2. Create an AMI of the web server, and launch `web-server-b` from it in the **public subnet of the other AZ** (`web-sg`).
3. (Optional failover) On each web server, list both app servers as upstream targets. Create `/etc/nginx/conf.d/attendance-upstream.conf`:

   ```nginx
   upstream attendance_app {
       server <APP_A_PRIVATE_IP>:5000;
       server <APP_B_PRIVATE_IP>:5000;
   }
   ```

   Then change `api.conf` to `proxy_pass http://attendance_app;` and run `sudo nginx -t && sudo systemctl reload nginx`.

Both web servers share the same RDS database. A single public address for users would need an Application Load Balancer (not used in this project).

## Screenshots

**Application**

| | |
|---|---|
| ![Add students](docs/screenshots/app-add-students.png) <br> **Add students** | ![Mark attendance](docs/screenshots/app-mark-attendance.png) <br> **Mark attendance** |
| ![Report](docs/screenshots/app-report.png) <br> **Attendance report** | |

**AWS infrastructure**

| | |
|---|---|
| ![VPC resource map](docs/screenshots/vpc-resoruce-map.png) <br> **VPC resource map** | ![RDS](docs/screenshots/rds-public-access-no.png) <br> **RDS: Public access = No** |
| ![Web server 1](docs/screenshots/ec2-instance-web-server-1.png) <br> **Web server 1** | ![Web server 2](docs/screenshots/ec2-instance-web-server-2.png) <br> **Web server 2** |
| ![App server 1](docs/screenshots/ec2-instance-app-server-1.png) <br> **App server 1** | ![App server 2](docs/screenshots/ec2-instance-app-server-2.png) <br> **App server 2** |
| ![web-sg](docs/screenshots/security-group-web-sg.png) <br> **web-sg inbound rules** | ![app-sg](docs/screenshots/security-group-app-sg.png) <br> **app-sg inbound rules** |
| ![db-sg](docs/screenshots/security-group-db-sg.png) <br> **db-sg inbound rules** | |
| ![App AMI](docs/screenshots/app-ami.png) <br> **App server AMI** | ![Web AMI](docs/screenshots/web-ami.png) <br> **Web server AMI** |

## Cost and cleanup

This project was built within the AWS Free Tier / new-account credits. To avoid charges, delete everything when you are done:

1. Terminate the web and app EC2 instances.
2. Delete the RDS instance (skip the final snapshot if you do not need it).
3. Deregister the AMI(s) and delete the associated snapshots.
4. Release any Elastic IPs.
5. Delete the VPC (this removes the subnets, route tables and Internet Gateway).
6. Check the Billing dashboard the next day to confirm nothing is still running.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Browser times out | `web-sg` has no HTTP 80 rule from `0.0.0.0/0`, wrong security group attached, or the browser switched to `https://` |
| 502 Bad Gateway | Wrong private IP in `api.conf`, `app-sg` does not allow 5000 from `web-sg`, or the `attendance` service is down |
| Page loads but data errors | Wrong values in `app.env`, schema not loaded, or `db-sg` does not allow 3306 from `app-sg` |
| `Access denied for user` | Incorrect database password in `app.env` |
| `ssh` times out | Your public IP changed. Update the SSH rule on `web-sg` to **My IP** |
| `Permission denied (publickey)` | Wrong `.pem` file or username (use `ec2-user`) |

Useful commands: `sudo systemctl status attendance`, `sudo journalctl -u attendance -n 50`, `sudo nginx -t`, `sudo systemctl reload nginx`.

## Future improvements

- HTTPS with AWS Certificate Manager and a custom domain on Route 53
- Application Load Balancer and Auto Scaling group across both AZs
- RDS Multi-AZ for database high availability
- AWS Secrets Manager or SSM Parameter Store instead of `app.env`
- Authentication and role-based access (teacher and admin)
- Infrastructure as Code with Terraform or CloudFormation
- CI/CD pipeline with GitHub Actions
- CloudWatch alarms and dashboards

## What I learned

- Designing a VPC with public and private subnets, and why the difference is the route table, not the name
- Enforcing least privilege with chained security groups instead of IP-based rules
- Keeping a database private and reaching it only through the application tier
- Avoiding NAT Gateway cost by building a server in a public subnet and cloning it with an AMI
- Running Flask in production with Gunicorn and systemd, and fronting it with an Nginx reverse proxy
- Debugging layer by layer (network, proxy, application, database)
