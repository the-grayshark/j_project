FROM ubuntu
 
RUN apt install -y python3 python3-pip

COPY requirements.txt /opt/j_project/requirements.txt
RUN cd /opt/j_project
RUN pip install -r requirements.txt

ENTRYPOINT j_project=/opt/j_project/main.py 

