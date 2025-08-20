# College Timetable Scheduler

A comprehensive web-based college timetable scheduling system using OR-Tools optimization and a modern web interface.

## ✨ Features

- **Modern Web Interface**: Clean, responsive design with tabbed navigation
- **Dual Algorithm Support**: 
  - Client-side basic scheduler for simple cases
  - Backend OR-Tools CP-SAT solver for complex optimization
- **Real-time Schedule Generation**: Generate timetables with constraint satisfaction
- **Export Capabilities**: Export schedules to Excel and PDF formats
- **Data Management**: Manage departments, subjects, rooms, and sections
- **Constraint Handling**: Hard and soft constraints for realistic scheduling
- **Debug-Friendly**: Comprehensive logging and error handling

## 🚀 Quick Start

### Prerequisites

- Python 3.8 or higher
- Modern web browser (Chrome, Firefox, Safari, Edge)

### Installation

1. **Install Python Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Create Data Directory**:
   ```bash
   mkdir data
   ```

3. **Copy Data Files**:
   Place the following files in the `data/` directory:
   - `teaching_assignments.json`
   - `timetable_project_structure.json`
   - `subject_data.json` (optional)
   - `faculty_data.json` (optional)

### Running the Application

1. **Start the Backend Server**:
   ```bash
   python server.py
   ```
   
   The server will start on `http://localhost:5000`

2. **Open Your Browser**:
   Navigate to `http://localhost:5000`

3. **Start Scheduling**:
   - Go to the "Generation" tab
   - Select Branch, Section, Year, and Semester
   - Choose Algorithm (Client-side or Backend)
   - Click "Generate Schedule"

## 📁 Project Structure

```
college-timetable-scheduler/
├── server.py                 # Flask backend server
├── solver_or_tools.py        # OR-Tools optimization solver
├── app.js                    # Frontend JavaScript logic
├── index.html                # Main web interface
├── style.css                 # Styling and responsive design
├── requirements.txt          # Python dependencies
├── data/                     # Data files directory
│   ├── teaching_assignments.json
│   ├── timetable_project_structure.json
│   ├── subject_data.json
│   └── faculty_data.json
└── README.md                 # This file
```

## 🔧 Configuration

### Teaching Assignments Format

The `teaching_assignments.json` file should follow this structure:

```json
{
  "CSE-CSE-A-4-1": [
    {
      "subjectCode": "CV&R",
      "faculty": "Dr. A. Rao",
      "hours_per_week": 4,
      "type": "THEORY"
    },
    {
      "subjectCode": "CSE-LAB",
      "faculty": "Ms. L. Iyer",
      "hours_per_week": 2,
      "type": "LAB"
    }
  ]
}
```

### Time Structure Format

The `timetable_project_structure.json` file defines the schedule structure:

```json
{
  "time_structure": {
    "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
    "periods": [
      {"id": "P1", "name": "Period 1", "start_time": "09:00", "end_time": "10:15", "duration": 75}
    ],
    "working_periods": ["P1", "P2", "P3", "P4", "P5", "P6"]
  },
  "rooms": {
    "regular": ["F01", "F02", "F03"],
    "lab": ["Computer Lab 1", "Computer Lab 2"],
    "special": ["Library", "Auditorium"]
  }
}
```

## 🎯 How to Use

### 1. Dashboard Tab
- View system statistics
- Quick access to main functions
- Department distribution overview

### 2. Data Management Tab
- **Departments**: Add/edit/delete departments
- **Subjects**: Manage subject codes, names, and types
- **Rooms**: Configure room types and capacities
- **Sections**: Set up class sections

### 3. Generation Tab
- Select branch, section, year, and semester
- Choose between client-side or backend algorithm
- Generate optimized timetables

### 4. Results Tab
- View generated timetables
- Export to Excel or PDF
- Analyze utilization statistics

## 🔧 Troubleshooting

### Backend Not Working?

1. **Check Server Status**:
   ```bash
   curl http://localhost:5000/api/health
   ```

2. **Test Solver**:
   ```bash
   curl http://localhost:5000/api/test-solver
   ```

3. **Check Console Logs**:
   - Open browser Developer Tools (F12)
   - Go to Console tab
   - Look for error messages

### Common Issues

1. **"No schedule generated"**:
   - Ensure `teaching_assignments.json` has data for your selected section
   - Check that the section key format matches: `"BRANCH-SECTION-YEAR-SEMESTER"`

2. **"Backend error"**:
   - Verify OR-Tools is installed: `pip install ortools`
   - Check server console for detailed error messages

3. **"No valid start positions"**:
   - Reduce hours per week for some subjects
   - Check if lab subjects have enough consecutive periods

### Debug Mode

Enable detailed logging by setting `debug=True` in the solver call:

```python
result = solve_timetable_or_tools(payload, debug=True)
```

## 🚀 Advanced Features

### Custom Constraints

Modify `solver_or_tools.py` to add custom constraints:

```python
# Example: Preferred time slots
for subject_code in preferred_morning_subjects:
    # Add constraint to schedule in morning periods only
    pass
```

### API Endpoints

- `GET /api/health` - Health check
- `GET /api/load-assignments` - Load teaching assignments
- `POST /api/generate` - Generate timetable
- `GET /api/test-solver` - Test solver functionality
- `GET /api/data/<filename>` - Access data files

### Performance Optimization

For large datasets:

1. **Increase Time Limit**:
   ```python
   result = solve_timetable_or_tools(payload, time_limit_seconds=60)
   ```

2. **Reduce Problem Size**:
   - Generate one section at a time
   - Use fewer time slots or rooms if possible

3. **Parallel Processing**:
   - The solver automatically uses multiple CPU cores

## 📊 Algorithm Details

### Client-side Algorithm
- **Type**: Greedy placement
- **Speed**: Fast (< 1 second)
- **Quality**: Basic constraint satisfaction
- **Best for**: Simple schedules, quick testing

### Backend OR-Tools Algorithm
- **Type**: Constraint Programming with CP-SAT
- **Speed**: Moderate (5-30 seconds)
- **Quality**: Optimal/near-optimal solutions
- **Best for**: Complex schedules, production use

### Constraints Handled
- **Hard Constraints**:
  - No teacher conflicts
  - No room conflicts
  - No section conflicts
  - Lab consecutive periods
  
- **Soft Constraints**:
  - Minimize teacher gaps
  - Balance workload
  - Preferred time slots

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## 📝 License

This project is licensed under the MIT License.

## 🆘 Support

If you encounter issues:

1. **Check this README** for common solutions
2. **Enable debug mode** to get detailed error messages
3. **Check the browser console** for frontend issues
4. **Review server logs** for backend problems

## 🔮 Future Enhancements

- [ ] Multi-semester planning
- [ ] Teacher preference input
- [ ] Room booking integration
- [ ] Mobile app support
- [ ] Advanced reporting features
- [ ] Database integration
- [ ] User authentication
- [ ] Schedule conflict resolution UI